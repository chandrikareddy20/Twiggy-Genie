import { Component, inject, ViewChild, ElementRef } from '@angular/core';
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
  mic: any;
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
    this.mic?.abort();
    this.tracking?.abort();
    this.liveStatus = '';
    if (this.speechAvailable) window.speechSynthesis.cancel();
  }
  ngOnDestroy() {
    this.stop();
  }
  voice() {
    if (this.listening) {
      this.mic.stop();
      return;
    }
    const w = window as any,
      Engine = w.SpeechRecognition || w.webkitSpeechRecognition;
    if (!Engine) {
      notice.set('Voice input unavailable in this browser. Type your message instead.');
      return;
    }
    const m = (this.mic = new Engine());
    m.lang = this.voiceLang;
    m.onresult = (e: any) => this.input.setValue(e.results[0][0].transcript);
    m.onerror = () => notice.set('Voice input stopped. Check microphone permissions.');
    m.onend = () => (this.listening = false);
    try {
      this.listening = true;
      m.start();
    } catch {
      this.listening = false;
      notice.set('Could not start the microphone. Type your request instead.');
    }
  }
  send(value = this.input.value) {
    const text = value.trim();
    if (!text || this.running || this.b.busy()) return;
    if (this.listening) {
      this.mic.abort();
      this.listening = false;
    }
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
