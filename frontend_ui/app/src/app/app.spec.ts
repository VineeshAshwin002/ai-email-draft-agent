import { TestBed } from '@angular/core/testing';
import { App } from './app';
import { vi } from 'vitest';

class MockWebSocket {
  static readonly OPEN = 1;
  static latest?: MockWebSocket;
  readyState = 0;
  sent: string[] = [];
  onopen?: (event: Event) => void;
  onmessage?: (event: MessageEvent<string>) => void;
  onerror?: (event: Event) => void;
  onclose?: (event: CloseEvent) => void;

  constructor(readonly url: string) {
    MockWebSocket.latest = this;
    queueMicrotask(() => {
      this.readyState = MockWebSocket.OPEN;
      this.onopen?.(new Event('open'));
    });
  }

  send(data: string): void {
    this.sent.push(data);
  }

  close(): void {
    this.readyState = 3;
    this.onclose?.(new CloseEvent('close'));
  }

  respond(payload: unknown): void {
    this.onmessage?.(
      new MessageEvent('message', { data: JSON.stringify(payload) })
    );
  }
}

describe('App', () => {
  beforeEach(async () => {
    await TestBed.configureTestingModule({
      imports: [App],
    }).compileComponents();
  });

  it('should create the app', () => {
    const fixture = TestBed.createComponent(App);
    const app = fixture.componentInstance;
    expect(app).toBeTruthy();
  });

  it('should render the chat welcome screen', async () => {
    const fixture = TestBed.createComponent(App);
    await fixture.whenStable();
    const compiled = fixture.nativeElement as HTMLElement;
    expect(compiled.querySelector('h1')?.textContent).toContain('What can I help you with?');
    expect(compiled.querySelector('textarea[aria-label="Message your assistant"]')).toBeTruthy();
  });

  it('sends a chat request to the API and displays the response', async () => {
    vi.stubGlobal('WebSocket', MockWebSocket);
    const fixture = TestBed.createComponent(App);
    fixture.detectChanges();

    const input = fixture.nativeElement.querySelector(
      'textarea[aria-label="Message your assistant"]'
    ) as HTMLTextAreaElement;
    input.value = 'Draft a follow-up email';
    input.dispatchEvent(new Event('input'));
    fixture.detectChanges();
    fixture.nativeElement.querySelector('form').dispatchEvent(
      new Event('submit', { bubbles: true, cancelable: true })
    );

    await new Promise((resolve) => setTimeout(resolve, 0));
    fixture.detectChanges();

    const socket = MockWebSocket.latest;
    expect(socket?.url).toBe('ws://localhost:8000/ws/chat');
    expect(socket?.sent).toEqual([
      JSON.stringify({ content: 'Draft a follow-up email' })
    ]);

    socket?.respond({ type: 'assistant', content: 'Here is your follow-up email.' });
    fixture.detectChanges();
    expect(fixture.nativeElement.textContent).toContain('Here is your follow-up email.');

    socket?.respond({ type: 'turn_complete' });
    fixture.detectChanges();
    expect(fixture.componentInstance['busy']()).toBe(false);
    vi.unstubAllGlobals();
  });

  it('shows a useful message when the WebSocket connection fails', async () => {
    vi.stubGlobal('WebSocket', MockWebSocket);
    const fixture = TestBed.createComponent(App);
    fixture.detectChanges();

    const input = fixture.nativeElement.querySelector(
      'textarea[aria-label="Message your assistant"]'
    ) as HTMLTextAreaElement;
    input.value = 'Hello';
    input.dispatchEvent(new Event('input'));
    fixture.detectChanges();
    fixture.nativeElement.querySelector('form').dispatchEvent(
      new Event('submit', { bubbles: true, cancelable: true })
    );
    await new Promise((resolve) => setTimeout(resolve, 0));

    MockWebSocket.latest?.onerror?.(new Event('error'));
    fixture.detectChanges();
    expect(fixture.nativeElement.textContent).toContain(
      'I could not connect to the assistant'
    );
    expect(fixture.componentInstance['busy']()).toBe(false);
    vi.unstubAllGlobals();
  });

  it('renders action checkboxes and sends all selected actions to the backend', async () => {
    vi.stubGlobal('WebSocket', MockWebSocket);
    const fixture = TestBed.createComponent(App);
    fixture.detectChanges();

    const input = fixture.nativeElement.querySelector(
      'textarea[aria-label="Message your assistant"]'
    ) as HTMLTextAreaElement;
    input.value = 'Draft an email';
    input.dispatchEvent(new Event('input'));
    fixture.detectChanges();
    fixture.nativeElement.querySelector('form').dispatchEvent(
      new Event('submit', { bubbles: true, cancelable: true })
    );
    await new Promise((resolve) => setTimeout(resolve, 0));

    const socket = MockWebSocket.latest;
    socket?.respond({
      type: 'multi_select',
      content: 'Select one or both actions to perform:',
      options: ['SAVE', 'SEND EMAIL']
    });
    fixture.detectChanges();

    const checkboxes = fixture.nativeElement.querySelectorAll(
      '.action-option input[type="checkbox"]'
    ) as NodeListOf<HTMLInputElement>;
    expect(checkboxes.length).toBe(2);
    checkboxes[0].checked = true;
    checkboxes[0].dispatchEvent(new Event('change'));
    checkboxes[1].checked = true;
    checkboxes[1].dispatchEvent(new Event('change'));
    fixture.detectChanges();
    fixture.nativeElement.querySelector('.action-submit').click();
    fixture.detectChanges();

    expect(socket?.sent[1]).toBe(
      JSON.stringify({ content: 'SAVE, SEND EMAIL' })
    );
    expect(fixture.nativeElement.textContent).toContain('SAVE, SEND EMAIL');
    vi.unstubAllGlobals();
  });

  it('renders email status messages as formatted text and mailto links', async () => {
    const fixture = TestBed.createComponent(App);
    fixture.detectChanges();

    fixture.componentInstance['messages'].set([
      {
        id: 1,
        role: 'assistant',
        content:
          '<escape> </escape>\n**Email Sent Successfully!**\n\n' +
          '- **Sent To:** [srikamali07@gmail.com](mailto:srikamali07@gmail.com)\n' +
          '- **Sent At:** 09-Dec-2026, 05:23 PM\n' +
          '- **Status:** Success'
      }
    ]);
    fixture.detectChanges();

    const bubble = fixture.nativeElement.querySelector('.message-bubble') as HTMLElement;
    expect(bubble.querySelector('strong')?.textContent).toBe('Email Sent Successfully!');
    expect(bubble.querySelector('a')?.getAttribute('href')).toBe(
      'mailto:srikamali07@gmail.com'
    );
    expect(bubble.textContent).not.toContain('<escape>');
    expect(bubble.textContent).not.toContain('**');
  });

  it('shows the email confirmation card and submits the selected approval', async () => {
    vi.stubGlobal('WebSocket', MockWebSocket);
    const fixture = TestBed.createComponent(App);
    fixture.detectChanges();

    const input = fixture.nativeElement.querySelector(
      'textarea[aria-label="Message your assistant"]'
    ) as HTMLTextAreaElement;
    input.value = 'Send the draft';
    input.dispatchEvent(new Event('input'));
    fixture.detectChanges();
    fixture.nativeElement.querySelector('form').dispatchEvent(
      new Event('submit', { bubbles: true, cancelable: true })
    );
    await new Promise((resolve) => setTimeout(resolve, 0));

    const socket = MockWebSocket.latest;
    socket?.respond({
      type: 'email_confirmation',
      content: 'Review the email before sending.',
      options: ['Send', 'Update', 'Cancel'],
      details: {
        to: 'recipient@example.com',
        cc: 'copy@example.com',
        bcc: null,
        subject: 'Email Agent',
        body: 'Hello, this is the draft.'
      }
    });
    fixture.detectChanges();

    const confirmation = fixture.nativeElement.querySelector(
      '[aria-label="Email confirmation"]'
    ) as HTMLElement;
    expect(confirmation.textContent).toContain('recipient@example.com');
    expect(confirmation.textContent).toContain('copy@example.com');
    expect(confirmation.textContent).toContain('Hello, this is the draft.');
    expect(confirmation.querySelectorAll('button').length).toBe(3);

    (confirmation.querySelector('.confirmation-update') as HTMLButtonElement).click();
    fixture.detectChanges();
    expect(socket?.sent[1]).toBe(JSON.stringify({ content: 'Update' }));
    expect(fixture.nativeElement.querySelector('[aria-label="Email confirmation"]')).toBeNull();
    vi.unstubAllGlobals();
  });
});
