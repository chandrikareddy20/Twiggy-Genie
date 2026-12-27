import { preview } from './preview';
﻿import { Component, untracked, effect, inject } from '@angular/core';
import { RouterOutlet, RouterLink, RouterLinkActive, Router } from '@angular/router';
import { Auth, Profiles, Basket, notice } from './api';
@Component({
  selector: 'app-root',
  imports: [RouterOutlet, RouterLink, RouterLinkActive],
  templateUrl: 'app.html',
})
export class App {
  preview = preview;
  a = inject(Auth);
  b = inject(Basket);
  profiles = inject(Profiles);
  router = inject(Router);
  notice = notice;
  get browsing() {
    return /^\/(?:home|restaurants|menu\/[^/?#]+)?(?:[?#]|$)/.test(this.router.url);
  }
  get itemCount() {
    return this.b.cart()?.items.reduce((sum, line) => sum + line.quantity, 0) ?? 0;
  }
  constructor() {
    effect((onCleanup) => {
      this.a.epoch();
      this.b.reset();
      this.profiles.current.set(null);
      if (this.a.token()) {
        untracked(() => this.b.update());
        const s = this.profiles
          .load()
          .subscribe({ next: (p) => this.profiles.current.set(p), error: () => {} });
        onCleanup(() => s.unsubscribe());
      }
    });
  }
}
