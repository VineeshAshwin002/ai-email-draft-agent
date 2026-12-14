import { AfterViewInit, Component, ElementRef, OnDestroy, ViewChild, signal } from '@angular/core';

type MessageRole = 'assistant' | 'user';

interface ChatMessage {
  id: number;
  role: MessageRole;
  content: string;
}

interface EmailConfirmation {
  to: string;
  cc: string | null;
  bcc: string | null;
  subject: string;
  body: string;
}

interface ServerEvent {
  type:
    | 'assistant'
    | 'prompt'
    | 'multi_select'
    | 'email_confirmation'
    | 'turn_complete'
    | 'error';
  content?: string;
  options?: string[];
  details?: EmailConfirmation;
}

@Component({
  selector: 'app-root',
  templateUrl: './app.html'
})
export class App implements AfterViewInit, OnDestroy {
  @ViewChild('messageList') private messageList?: ElementRef<HTMLElement>;
  @ViewChild('messageInput') private messageInput?: ElementRef<HTMLTextAreaElement>;

  protected readonly messages = signal<ChatMessage[]>([]);
  protected readonly draft = signal('');
  protected readonly busy = signal(false);
  protected readonly awaitingInput = signal(false);
  protected readonly connected = signal(false);
  protected readonly actionOptions = signal<string[]>([]);
  protected readonly selectedActionOptions = signal<string[]>([]);
  protected readonly emailConfirmation = signal<EmailConfirmation | null>(null);

  private socket?: WebSocket;
  private pendingMessage?: string;
  private failedSocket?: WebSocket;
  private nextMessageId = 0;

  ngAfterViewInit(): void {
    this.scrollToLatest();
  }

  ngOnDestroy(): void {
    this.socket?.close();
  }

  protected updateDraft(event: Event): void {
    const textarea = event.target as HTMLTextAreaElement;
    this.draft.set(textarea.value);
    textarea.style.height = 'auto';
    textarea.style.height = `${Math.min(textarea.scrollHeight, 160)}px`;
  }

  protected formatAssistantMessage(content: string): string {
    const escaped = content
      .replace(/<\/?escape>/gi, '')
      .replace(/[&<>"']/g, (character) => {
        const entities: Record<string, string> = {
          '&': '&amp;',
          '<': '&lt;',
          '>': '&gt;',
          '"': '&quot;',
          "'": '&#39;'
        };
        return entities[character];
      });
    const linked = escaped.replace(
      /\[([^\]]+)\]\(mailto:([^)]+)\)/g,
      '<a href="mailto:$2">$1</a>'
    );
    const formatted = linked.replace(/\*\*(.+?)\*\*/g, '<strong>$1</strong>');
    return formatted
      .split('\n')
      .map((line) => (line.startsWith('- ') ? `&bull; ${line.slice(2)}` : line))
      .join('<br>');
  }

  protected handleKeydown(event: KeyboardEvent): void {
    if (event.key === 'Enter' && !event.shiftKey) {
      event.preventDefault();
      this.sendMessage();
    }
  }

  protected sendMessage(event?: Event): void {
    event?.preventDefault();
    const content = this.draft().trim();
    if (!content || (this.busy() && !this.awaitingInput())) {
      return;
    }

    this.submitContent(content, content);
  }

  protected toggleActionOption(option: string, event: Event): void {
    const checked = (event.target as HTMLInputElement).checked;
    this.selectedActionOptions.update((selected) =>
      checked
        ? [...selected, option]
        : selected.filter((item) => item !== option)
    );
  }

  protected submitActionSelection(): void {
    if (!this.actionOptions().length || this.busy()) {
      return;
    }
    const selected = this.selectedActionOptions();
    const content = selected.length ? selected.join(', ') : 'NONE';
    const display = selected.length ? selected.join(', ') : 'No actions selected';
    this.actionOptions.set([]);
    this.selectedActionOptions.set([]);
    this.submitContent(content, display);
  }

  protected submitEmailConfirmation(choice: 'Send' | 'Update' | 'Cancel'): void {
    if (!this.emailConfirmation() || this.busy()) {
      return;
    }
    this.emailConfirmation.set(null);
    this.submitContent(choice, choice);
  }

  private submitContent(content: string, displayContent: string): void {
    this.addMessage('user', displayContent);
    this.draft.set('');
    this.resetTextarea();
    this.busy.set(true);
    this.awaitingInput.set(false);

    if (this.socket?.readyState === WebSocket.OPEN) {
      this.sendOverSocket(content);
      return;
    }

    this.pendingMessage = content;
    this.connect();
  }

  protected useSuggestion(suggestion: string): void {
    this.draft.set(suggestion);
    this.sendMessage();
  }

  protected startNewChat(): void {
    this.socket?.close();
    this.socket = undefined;
    this.pendingMessage = undefined;
    this.messages.set([]);
    this.draft.set('');
    this.busy.set(false);
    this.awaitingInput.set(false);
    this.connected.set(false);
    this.actionOptions.set([]);
    this.selectedActionOptions.set([]);
    this.emailConfirmation.set(null);
    this.resetTextarea();
    this.messageInput?.nativeElement.focus();
  }

  private connect(): void {
    const configuredApiBase =
      document.querySelector<HTMLMetaElement>('meta[name="chat-api-base"]')?.content.trim();
    const apiBase =
      configuredApiBase || `${window.location.protocol}//${window.location.hostname}:8000`;
    const socketUrl = new URL('/ws/chat', apiBase);
    socketUrl.protocol = window.location.protocol === 'https:' ? 'wss:' : 'ws:';
    const socket = new WebSocket(socketUrl.toString());
    this.socket = socket;

    socket.onopen = () => {
      if (this.socket !== socket) {
        return;
      }
      this.connected.set(true);
      if (this.pendingMessage) {
        const message = this.pendingMessage;
        this.pendingMessage = undefined;
        this.sendOverSocket(message);
      }
    };

    socket.onmessage = (event: MessageEvent<string>) => {
      if (this.socket === socket) {
        try {
          this.handleServerEvent(JSON.parse(event.data) as ServerEvent);
        } catch {
          this.failConnection(
            socket,
            'The assistant returned an invalid response. Please try again.'
          );
        }
      }
    };

    socket.onerror = () => {
      this.failConnection(
        socket,
        'I could not connect to the assistant. Check that the chat API is running, then try again.'
      );
    };

    socket.onclose = () => {
      if (this.socket !== socket) {
        return;
      }
      this.connected.set(false);
      if (this.busy() && this.failedSocket !== socket) {
        this.addMessage('assistant', 'The chat connection was interrupted. Please reconnect and try again.');
        this.busy.set(false);
        this.awaitingInput.set(false);
        this.actionOptions.set([]);
        this.selectedActionOptions.set([]);
        this.emailConfirmation.set(null);
      }
      this.socket = undefined;
    };
  }

  private sendOverSocket(content: string): void {
    try {
      this.socket?.send(JSON.stringify({ content }));
    } catch {
      if (this.socket) {
        this.failConnection(this.socket, 'Your message could not be sent. Please reconnect and try again.');
      }
    }
  }

  private failConnection(socket: WebSocket, message: string): void {
    if (this.socket !== socket || this.failedSocket === socket) {
      return;
    }
    this.failedSocket = socket;
    this.addMessage('assistant', message);
    this.busy.set(false);
    this.awaitingInput.set(false);
    this.actionOptions.set([]);
    this.selectedActionOptions.set([]);
    this.emailConfirmation.set(null);
  }

  private handleServerEvent(message: ServerEvent): void {
    switch (message.type) {
      case 'assistant':
        if (message.content) {
          this.addMessage('assistant', message.content);
        }
        break;
      case 'prompt':
        this.emailConfirmation.set(null);
        this.actionOptions.set([]);
        this.selectedActionOptions.set([]);
        if (message.content && !message.content.startsWith('Please provide the requested information')) {
          this.addMessage('assistant', message.content);
        }
        this.awaitingInput.set(true);
        this.busy.set(false);
        break;
      case 'multi_select':
        this.emailConfirmation.set(null);
        this.actionOptions.set(message.options ?? []);
        this.selectedActionOptions.set([]);
        if (message.content) {
          this.addMessage('assistant', message.content);
        }
        this.awaitingInput.set(true);
        this.busy.set(false);
        break;
      case 'email_confirmation':
        this.emailConfirmation.set(message.details ?? null);
        this.actionOptions.set([]);
        this.selectedActionOptions.set([]);
        this.awaitingInput.set(true);
        this.busy.set(false);
        break;
      case 'turn_complete':
        this.emailConfirmation.set(null);
        this.actionOptions.set([]);
        this.selectedActionOptions.set([]);
        this.awaitingInput.set(false);
        this.busy.set(false);
        break;
      case 'error':
        this.addMessage('assistant', message.content ?? 'Something went wrong while processing your request.');
        this.emailConfirmation.set(null);
        this.actionOptions.set([]);
        this.selectedActionOptions.set([]);
        this.awaitingInput.set(false);
        this.busy.set(false);
        break;
    }
  }

  private addMessage(role: MessageRole, content: string): void {
    this.messages.update((messages) => [
      ...messages,
      { id: this.nextMessageId++, role, content }
    ]);
    this.scrollToLatest();
  }

  private scrollToLatest(): void {
    setTimeout(() => {
      const container = this.messageList?.nativeElement;
      if (container) {
        if (typeof container.scrollTo === 'function') {
          container.scrollTo({ top: container.scrollHeight, behavior: 'smooth' });
        } else {
          container.scrollTop = container.scrollHeight;
        }
      }
    });
  }

  private resetTextarea(): void {
    if (this.messageInput) {
      this.messageInput.nativeElement.style.height = 'auto';
    }
  }
}
