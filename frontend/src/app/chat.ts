import { Component, ChangeDetectorRef, NgZone, inject, ViewChild, ElementRef } from '@angular/core';
import { HttpEventType } from '@angular/common/http';
import { RouterLink } from '@angular/router';
import { FormControl, ReactiveFormsModule } from '@angular/forms';
import { Subscription, finalize } from 'rxjs';
import { Genie, Basket, Profiles, notice, Auth, base } from './api';
import { Message, Thread } from './models';

@Component({
  imports: [RouterLink, ReactiveFormsModule],
  templateUrl: 'chat.html',
})
export class Chat {
  api = inject(Genie);
  b = inject(Basket);
  profiles = inject(Profiles);
  input = new FormControl('', { nonNullable: true });
  threads: Thread[] = [];
  messages: Message[] = [];
  id: string | null = null;
  running = false;
  replyTo: string | null = null;
  approval = '';
  approvalLabel = '';
  expires = '';
  preview = '';
  resetApproval() {
    this.approval = '';
    this.replyTo = null;
    this.expires = '';
    this.preview = '';
  }
  sub?: Subscription;
  private zone = inject(NgZone);
  private changes = inject(ChangeDetectorRef);
  private mic?: { abort(): void; stop(): void };
  private voiceSession = 0;
  private stopTimer?: number;
  private statusText = '';
  get voiceStatus() {
    return this.statusText;
  }
  set voiceStatus(value: string) {
    this.statusText = value;
    this.changes.markForCheck();
  }
  listening = false;
  voiceLang = 'en-IN';
  readAloud = false;
  speechAvailable = 'speechSynthesis' in window;
  auth = inject(Auth);
  tracking?: AbortController;
  liveStatus = '';
  speak(text: string) {
    if (!this.readAloud || !this.speechAvailable || !text) return;
    window.speechSynthesis.cancel();
    const utterance = new SpeechSynthesisUtterance(text);
    utterance.lang = /[ऀ-ॿ]/.test(text) ? 'hi-IN' : this.voiceLang;
    window.speechSynthesis.speak(utterance);
  }
  async watchOrder(id: string, status: string) {
    this.tracking?.abort();
    const controller = (this.tracking = new AbortController());
    this.liveStatus = status.replaceAll('_', ' ');
    if (['DELIVERED', 'CANCELLED'].includes(status)) return;
    try {
      const response = await fetch(base + '/orders/' + encodeURIComponent(id) + '/events', {
        headers: { Authorization: 'Bearer ' + this.auth.token() },
        signal: controller.signal,
        redirect: 'error',
      });
      if (!response.ok || !response.body) throw Error();
      const reader = response.body.pipeThrough(new TextDecoderStream()).getReader();
      let buffer = '';
      while (true) {
        const { done, value } = await reader.read();
        if (done) break;
        buffer += value;
        const parts = buffer.split('\n\n');
        buffer = parts.pop() || '';
        for (const part of parts) {
          if (!part.startsWith('data: ')) continue;
          const e = JSON.parse(part.slice(6));
          if (controller.signal.aborted || e.orderId !== id || e.status === status) continue;
          status = e.status;
          this.liveStatus = status.replaceAll('_', ' ');
          this.messages.push({
            role: 'assistant',
            text: 'Delivery update · ' + this.liveStatus,
            orderId: id,
          });
          this.scroll();
        }
      }
      if (!['CANCELLED', 'DELIVERED'].includes(status)) throw Error();
    } catch {
      if (!controller.signal.aborted)
        this.liveStatus = 'Updates interrupted. Open the order to refresh.';
    }
  }
  prompts = ['Find spicy vegetarian food under ₹300', 'Show my total', 'Track my latest order'];
  @ViewChild('log') log?: ElementRef<HTMLElement>;
  constructor() {
    this.history();
  }
  history() {
    this.api.threads().subscribe({ next: (r) => (this.threads = r), error: () => {} });
  }
  open(t?: Thread) {
    this.stop();
    this.resetApproval();
    this.id = t?.id || null;
    this.messages = [...(t?.messages || [])];
    this.input.reset();
    this.scroll();
  }
  scroll() {
    setTimeout(() => {
      const el = this.log?.nativeElement;
      if (el) el.scrollTop = el.scrollHeight;
    });
  }
  stop() {
    this.sub?.unsubscribe();
    this.cancelVoice();
    this.tracking?.abort();
    this.liveStatus = '';
    if (this.speechAvailable) window.speechSynthesis.cancel();
  }
  ngOnDestroy() {
    this.stop();
  }
  private cancelVoice() {
    ++this.voiceSession;
    window.clearTimeout(this.stopTimer);
    const mic = this.mic;
    this.mic = undefined;
    this.listening = false;
    this.voiceStatus = '';
    mic?.abort();
  }

  async voice() {
    if (this.running) return;
    if (this.listening) {
      if (!this.mic) return this.cancelVoice();
      this.voiceStatus = 'Finishing dictation…';
      window.clearTimeout(this.stopTimer);
      this.stopTimer = window.setTimeout(() => this.cancelVoice(), 3000);
      this.mic.stop();
      return;
    }
    const w = window as any;
    const Engine = w.SpeechRecognition || w.webkitSpeechRecognition;
    const fallback = /Windows/.test(navigator.userAgent)
      ? ' You can also click the message box and press Windows + H.'
      : ' You can also use keyboard dictation.';
    if (!window.isSecureContext) {
      this.voiceStatus = 'Open Genie on localhost, 127.0.0.1 or HTTPS to use the microphone.';
      return;
    }
    if (!Engine || !navigator.mediaDevices?.getUserMedia) {
      this.voiceStatus = 'Voice input is unavailable in this browser. Try Chrome.' + fallback;
      return;
    }
    const session = ++this.voiceSession;
    const current = () => session === this.voiceSession;
    const finish = (message: string) =>
      this.zone.run(() => {
        if (!current()) return;
        ++this.voiceSession;
        window.clearTimeout(this.stopTimer);
        this.mic = undefined;
        this.listening = false;
        this.voiceStatus = message;
      });
    const fail = (code: string) => {
      const denied =
        'Microphone blocked. Allow microphone access in site settings and system privacy settings, then retry.';
      const device =
        'No usable microphone. Check the selected input device and close other recording apps.';
      const errors: Record<string, string> = {
        NotAllowedError: denied,
        SecurityError: denied,
        'not-allowed': denied,
        NotFoundError: device,
        NotReadableError: device,
        'audio-capture': device,
        'no-speech': 'No speech detected. Try again and speak after Listening appears.',
        network:
          'The browser could not reach its speech service. Check your connection.' + fallback,
        'service-not-allowed':
          'Speech recognition is disabled in this browser. Try Chrome.' + fallback,
        'language-not-supported': 'Choose another voice language and try again.',
      };
      finish(errors[code] || 'Voice input stopped. Try again.' + fallback);
    };
    this.listening = true;
    this.voiceStatus = 'Checking microphone access…';
    if (this.speechAvailable) window.speechSynthesis.cancel();
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      stream.getTracks().forEach((track) => track.stop());
      if (!current()) return;
      const mic = new Engine();
      this.mic = mic;
      mic.lang = this.voiceLang;
      mic.interimResults = true;
      mic.continuous = false;
      const draft = this.input.value.trimEnd();
      let heard = false;
      this.voiceStatus = 'Starting microphone…';
      mic.onstart = () =>
        this.zone.run(() => {
          if (current()) this.voiceStatus = 'Listening… Speak now.';
        });
      mic.onresult = (event: any) =>
        this.zone.run(() => {
          if (!current()) return;
          const text = Array.from(event.results, (result: any) => result[0].transcript)
            .join(' ')
            .trim();
          if (!text) return;
          heard = true;
          this.input.setValue([draft, text].filter(Boolean).join(' '));
        });
      mic.onerror = (event: { error: string }) => fail(event.error);
      mic.onend = () =>
        finish(heard ? 'Review your message before sending.' : 'No speech detected. Try again.');
      mic.start();
    } catch (error) {
      fail(error instanceof Error ? error.name : '');
    }
  }
  send(value = this.input.value) {
    const text = value.trim();
    if (!text || this.running || this.b.busy()) return;
    this.cancelVoice();
    this.input.reset();
    const reply: Message = { role: 'assistant', text: '', tools: [], dishes: [] };
    this.messages.push({ role: 'user', text }, reply);
    this.scroll();
    const requestId = crypto.randomUUID(),
      replyTo = this.replyTo;
    this.resetApproval();
    this.b.invalidate();
    this.running = true;
    let offset = 0,
      complete = false;
    this.sub = this.api
      .stream(this.id, text, requestId, replyTo)
      .pipe(
        finalize(() => {
          this.running = false;
          this.history();
          if (!complete) {
            this.resetApproval();
            this.b.update();
          }
          if (!reply.text)
            reply.text = complete ? 'See the results above.' : 'Response interrupted.';
          this.scroll();
        }),
      )
      .subscribe({
        next: (event) => {
          const end = event.type === HttpEventType.Response;
          const raw = end
            ? event.body
            : event.type === HttpEventType.DownloadProgress
              ? event.partialText
              : null;
          if (!raw) return;
          const limit = end ? raw.length : raw.lastIndexOf('\n') + 1;
          if (limit > offset) {
            try {
              for (const line of raw.slice(offset, limit).split('\n')) {
                if (!line.trim()) continue;
                const e = JSON.parse(line);
                switch (e.type) {
                  case 'thread':
                    this.id = e.id;
                    break;
                  case 'delta':
                    reply.text += e.text;
                    break;
                  case 'tool_start':
                    reply.tools!.push(e.label);
                    break;
                  case 'dishes':
                    reply.dishes = e.items;
                    break;
                  case 'tool_complete':
                    reply.tools![reply.tools!.length - 1] =
                      e.label + ' · ' + (e.code === 'OK' ? 'Done' : e.code);
                    break;
                  case 'cart':
                    this.b.cart.set(e.cart);
                    break;
                  case 'preview':
                    this.preview = e.preview.text;
                    this.expires = new Date(e.preview.expiresAt).toLocaleTimeString();
                    break;
                  case 'order_status':
                    reply.orderId = e.orderId;
                    void this.watchOrder(e.orderId, e.status);
                    break;
                  case 'confirmation_required':
                    this.approval =
                      e.kind === 'cancel'
                        ? 'Confirm cancellation'
                        : e.kind === 'extra'
                          ? 'Confirm again'
                          : 'Yes, place my order';
                    this.approvalLabel = this.approval + (e.total ? ' · ₹' + e.total : '');
                    break;
                  case 'done':
                    complete = e.requestId === requestId;
                    if (complete && this.approval) this.replyTo = requestId;
                    if (complete) this.speak(reply.text);
                    break;
                  case 'error':
                    notice.set(e.message);
                    break;
                }
              }
              offset = limit;
              this.scroll();
            } catch {
              notice.set('Invalid chat response. Please retry.');
              this.stop();
              return;
            }
          }
        },
        error: () => {},
      });
  }
}
