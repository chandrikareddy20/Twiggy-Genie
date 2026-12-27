import { Component, inject, Input, signal } from '@angular/core';
import { ActivatedRoute, RouterLink } from '@angular/router';
import { DatePipe } from '@angular/common';
import { timer } from 'rxjs';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { Basket, Orders, Tracking } from './api';
import { Order, Dish } from './models';
import { Quantity, DishCard } from './cards';
@Component({
  selector: 'basket-panel',
  imports: [Quantity, RouterLink, DatePipe],
  templateUrl: 'basket.html',
})
export class Panel {
  @Input() mode = 'chat';
  b = inject(Basket);
  ngOnInit() {
    if (this.mode === 'confirm') this.b.invalidate();
    this.b.update('/cart', undefined, false, this.mode === 'confirm');
  }
  constructor() {
    timer(0, 1000)
      .pipe(takeUntilDestroyed())
      .subscribe(() => {
        const p = this.b.preview();
        if (p && Date.parse(p.expiresAt) <= Date.now()) {
          this.b.invalidate();
          this.expired = true;
        }
      });
  }
  expired = false;
}
@Component({
  imports: [Panel],
  template: `<section class="card narrow"><basket-panel [mode]="mode" /></section>`,
})
export class Checkout {
  mode = inject(ActivatedRoute).snapshot.routeConfig!.path!;
}
@Component({
  imports: [RouterLink, DatePipe, DishCard],
  template: `<div class="wrap">
    <h1>Order history</h1>
    @if (!orders) {
      <div class="skeleton"></div>
      <button (click)="load()">Reload</button>
    }
    @for (o of orders; track o.id) {
      <section class="card stack">
        <div class="row">
          <h3>{{ o.restaurant }} · ₹{{ o.total }}</h3>
          {{ o.status }}
        </div>
        {{ o.createdAt | date: 'medium' }} · {{ o.address }}
        @for (l of o.items; track l.dish.id) {
          <div class="row">
            {{ l.quantity }} × {{ l.dish.name }} ({{ l.dish.restaurant.name }}) · ₹{{ l.quantity * l.dish.price
            }}<button class="light" (click)="toggle(l.dish.id)">
              {{ liked(l.dish.id) ? '♥ Saved' : '♡ Favourite' }}
            </button>
          </div>
        }
        <div class="actions">
          <a [routerLink]="['/track', o.id]">Order #{{ o.id }} →</a
          ><button
            [disabled]="b.busy()"
            (click)="b.update('/cart/reorder', { orderId: o.id }, true)"
          >
            Reorder & recheck
          </button>
        </div>
      </section>
    }
    @if (orders?.length === 0) {
      <p>No orders yet.</p>
    }
    <h2>Favourite dishes</h2>
    <div class="grid">
      @for (d of favourites; track d.id) {
        <dish-card [d]="d" />
      }
    </div>
  </div>`,
})
export class History {
  api = inject(Orders);
  b = inject(Basket);
  orders?: Order[];
  favourites: Dish[] = [];
  constructor() {
    this.load();
  }
  load() {
    this.api.history().subscribe({
      next: (r) => {
        this.orders = r.orders;
        this.favourites = r.favourites;
      },
      error: () => {},
    });
  }
  liked(id: string) {
    return this.favourites.some((d) => d.id === id);
  }
  toggle(id: string) {
    this.api.favourite(id).subscribe({ next: (r) => (this.favourites = r), error: () => {} });
  }
}
@Component({
  imports: [RouterLink],
  template: `<section class="card narrow">
    <h1>Order #{{ id }}</h1>
    @if (stale) {
      <p role="status">Updates interrupted. Retrying…</p>
    }
    @if (order(); as o) {
      <h3>{{ o.restaurant }}</h3>
      <p>{{ o.address }} · ₹{{ o.total }}</p>
      @if (o.status === 'CANCELLED') {
        <b>Cancelled</b>
      } @else {
        @if (o.status !== 'DELIVERED') {
          <p>{{ o.eta == null ? 'ETA unavailable' : 'Estimated arrival in ' + o.eta + ' min' }}</p>
        }
        <ol>
          @for (s of steps; track s; let i = $index) {
            <li
              [class.done]="i <= steps.indexOf(o.status)"
              [attr.aria-current]="s === o.status ? 'step' : null"
            >
              {{ s.replaceAll('_', ' ') }}
            </li>
          }
        </ol>
      }
      @if (o.cancellable && !stale) {
        <button (click)="cancel()" [disabled]="busy">Cancel order</button>
      } @else {
        <p>Cancellation unavailable</p>
      }
    }
    <a routerLink="/orders"> All orders →</a>
  </section>`,
})
export class Track {
  id = inject(ActivatedRoute).snapshot.params['id'];
  api = inject(Orders);
  order = signal<Order | null>(null);
  stale = false;
  busy = false;
  steps = ['PLACED', 'ACCEPTED', 'PREPARING', 'OUT_FOR_DELIVERY', 'DELIVERED'];
  constructor() {
    inject(Tracking)
      .watch(this.id)
      .pipe(takeUntilDestroyed())
      .subscribe((o) => {
        this.stale = !o;
        if (o && this.order()?.status !== 'CANCELLED') this.order.set(o);
      });
  }
  cancel() {
    this.busy = true;
    this.api.cancel(this.id).subscribe({
      next: (o) => {
        this.order.set(o);
        this.busy = false;
      },
      error: () => (this.busy = false),
    });
  }
}
