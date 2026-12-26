import { Component, inject, ViewChild, ElementRef } from '@angular/core';
import { HttpEventType } from '@angular/common/http';
import { RouterLink } from '@angular/router';
import { FormControl, ReactiveFormsModule } from '@angular/forms';
import { Subscription, finalize } from 'rxjs';
import { Genie, Basket, Profiles, notice } from './api';
import { Message, Thread } from './models';
import { Panel } from './orders';
import { DishCard } from './cards';
@Component({
  imports: [RouterLink, ReactiveFormsModule, Panel, DishCard],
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
  sub?: Subscription;
  mic: any;
  listening = false;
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
    m.lang = 'en-IN';
    m.onresult = (e: any) => this.input.setValue(e.results[0][0].transcript);
    m.onerror = () => notice.set('Voice input stopped. Check microphone permissions.');
    m.onend = () => (this.listening = false);
    m.start();
    this.listening = true;
  }
  send(value = this.input.value) {
    const text = value.trim();
    if (!text || this.running || this.b.busy()) return;
    this.input.reset();
    const reply: Message = { role: 'assistant', text: '', tools: [], dishes: [] };
    this.messages.push({ role: 'user', text }, reply);
    this.scroll();
    if (/^yes,? place my order[.!]?$/i.test(text) && this.b.preview()) {
      reply.text = 'Review the preview in your cart and use Confirm order to finish.';
      return;
    }
    this.b.invalidate();
    this.running = true;
    let offset = 0,
      review = false,
      complete = false;
    this.sub = this.api
      .stream(this.id, text)
      .pipe(
        finalize(() => {
          this.running = false;
          this.history();
          this.b.update('/cart', undefined, false, complete && review);
          if (complete && review)
            reply.text += ' Check your cart for the order preview and any validation messages.';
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
                  case 'tool':
                    reply.tools!.push(e.label);
                    break;
                  case 'dishes':
                    reply.dishes = e.items;
                    break;
                  case 'preview_requested':
                    review = true;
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
          complete = end;
        },
        error: () => {},
      });
  }
}
