import { Component, OnDestroy, inject } from '@angular/core';
import { RouterLink, ActivatedRoute, Router } from '@angular/router';
import { HttpClient } from '@angular/common/http';
import { FormControl, ReactiveFormsModule } from '@angular/forms';
import { finalize, Observable } from 'rxjs';
import { Auth, base, Basket, Menus, notice, Restaurants } from './api';
import { Dish, Restaurant } from './models';

interface Group {
  id: string;
  organizer: boolean;
  invite: string | null;
  version: string;
  total: number;
  entries: {
    label: string;
    mine: boolean;
    dishId: string;
    restaurant: string;
    name: string;
    quantity: number;
    subtotal: number;
  }[];
}
@Component({
  imports: [RouterLink, ReactiveFormsModule],
  template: ` <div class="wrap">
    <h1>Group order</h1>
    @if (!group) {
      <p>
        Start with an empty cart. Everyone adds their own items from any open restaurant in the delivery city. The organizer
        pays and confirms.
      </p>
      <button [disabled]="busy" (click)="create()">Create group</button>
    } @else {
      <div class="grid">
        <section class="card stack">
          <h3>{{ group.organizer ? 'Your group' : 'Shared cart' }}</h3>
          @if (invite) {
            <label
              >Private invitation · valid for two hours<input
                readonly
                [value]="invite"
                (focus)="select($event)" /></label
            ><button class="light" (click)="copy()">Copy link</button>
          }
          @for (line of group.entries; track $index) {
            <div class="line">
              <b>{{ line.mine ? 'You' : line.label }}</b> · {{ line.quantity }} × {{ line.name }} ({{ line.restaurant }}) ·
              ₹{{ line.subtotal }}
              @if (line.mine) {
                <div class="actions">
                  <button [disabled]="busy" (click)="set(line.dishId, line.quantity - 1)">−</button
                  ><button [disabled]="busy" (click)="set(line.dishId, line.quantity + 1)">
                    +
                  </button>
                </div>
              }
            </div>
          }
          <b>Total including fees · ₹{{ group.total }}</b>
          @if (shares.length) {
            <h3>Suggested split</h3>
            <p>Each person covers their dishes. Shared fees are divided equally among contributors. Settle separately.</p>
            @for (share of shares; track share.label) {
              <div class="line">{{ share.mine ? 'You' : share.label }} · ₹{{ share.amount }}</div>
            }
          }
          <button class="light" (click)="refresh()" [disabled]="busy">Refresh contributions</button>
          @if (group.organizer) {
            @if (group.entries.length) {
              <a routerLink="/cart" class="btn">Review and confirm →</a>
            }
            <button class="light" (click)="exit()" [disabled]="busy">
              End group and empty cart
            </button>
          }
        </section>
        <section class="card stack">
          <h3>Add your dishes</h3>
          <select [formControl]="restaurant" aria-label="Restaurant" (change)="load()">
            <option value="">Select restaurant</option>
            @for (r of restaurants; track r.id) {
              <option [value]="r.id">{{ r.name }}</option>
            }
          </select>
          @for (d of dishes; track d.id) {
            <div class="line">
              <b>{{ d.name }} · ₹{{ d.price }}</b>
              <p>{{ d.vegType }} · Allergens {{ d.allergens.join(', ') || 'None declared' }}</p>
              <button [disabled]="busy || !!d.warnings.length" (click)="set(d.id, count(d.id) + 1)">
                Add
              </button>
            </div>
          }
        </section>
      </div>
    }
  </div>`,
})
export class GroupPage implements OnDestroy {
  http = inject(HttpClient);
  basket = inject(Basket);
  auth = inject(Auth);
  route = inject(ActivatedRoute);
  router = inject(Router);
  api = inject(Restaurants);
  menus = inject(Menus);
  group?: Group;
  busy = false;
  invite = '';
  restaurants: Restaurant[] = [];
  dishes: Dish[] = [];
  restaurant = new FormControl('');
  url = base + '/groups';
  pollTimer?: number;
  constructor() {
    const code = this.route.snapshot.fragment;
    if (code) {
      sessionStorage.setItem('twiggyInvite', code);
      history.replaceState(null, '', '/group');
    }
    if (!this.auth.token()) {
      this.router.navigate(['/login'], { queryParams: { next: '/group' } });
      return;
    }
    this.pollTimer = window.setInterval(() => {
      if (this.group && !this.busy) this.refresh();
    }, 5000);
    const pending = sessionStorage.getItem('twiggyInvite');
    if (pending) {
      sessionStorage.removeItem('twiggyInvite');
      this.request(this.http.post<Group>(this.url + '/join', { code: pending }));
    } else if (sessionStorage.getItem('twiggyGroup')) this.refresh();
    this.api
      .search({ available: 'true' })
      .subscribe({ next: (data) => (this.restaurants = data.restaurants), error: () => {} });
  }
  ngOnDestroy() {
    if (this.pollTimer !== undefined) window.clearInterval(this.pollTimer);
  }
  shares: { label: string; mine: boolean; amount: string }[] = [];

  split(group: Group) {
    const members = new Map<string, { mine: boolean; paise: number }>();
    let fees = Math.round(group.total * 100);
    for (const line of group.entries) {
      const cost = Math.round(line.subtotal * 100);
      fees -= cost;
      const previous = members.get(line.label)?.paise ?? 0;
      members.set(line.label, { mine: line.mine, paise: previous + cost });
    }
    const count = members.size;
    if (!count) return [];
    const base = Math.floor(fees / count);
    const extra = fees - base * count;
    return [...members].sort(([a], [b]) => a.localeCompare(b, 'en')).map(([label, member], i) => ({
      label,
      mine: member.mine,
      amount: ((member.paise + base + Number(i < extra)) / 100).toFixed(2),
    }));
  }

  request(req: Observable<Group>) {
    this.busy = true;
    req.pipe(finalize(() => (this.busy = false))).subscribe({
      next: (g) => {
        this.group = g;
        this.shares = this.split(g);
        sessionStorage.setItem('twiggyGroup', g.id);
        if (g.invite)
          sessionStorage.setItem('invite-' + g.id, location.origin + '/group#' + g.invite);
        this.invite = g.organizer ? sessionStorage.getItem('invite-' + g.id) || '' : '';
        if (g.organizer) {
          this.basket.invalidate();
          this.basket.update();
        }
      },
      error: (e) => {
        if (e.status === 404) {
          sessionStorage.removeItem('twiggyGroup');
          this.group = undefined;
        }
      },
    });
  }
  create() {
    this.request(this.http.post<Group>(this.url, {}));
  }
  refresh() {
    this.request(this.http.get<Group>(this.url + '/' + sessionStorage.getItem('twiggyGroup')));
  }
  load() {
    this.dishes = [];
    if (this.restaurant.value)
      this.menus
        .load(this.restaurant.value)
        .subscribe({ next: (x) => (this.dishes = x.dishes), error: () => {} });
  }
  count(id: string) {
    return this.group?.entries.find((l) => l.mine && l.dishId === id)?.quantity || 0;
  }
  set(dishId: string, quantity: number) {
    this.request(
      this.http.post<Group>(this.url + '/' + this.group!.id + '/items', {
        dishId,
        quantity,
        version: this.group!.version,
      }),
    );
  }
  select(e: Event) {
    (e.target as HTMLInputElement).select();
  }
  async copy() {
    try {
      await navigator.clipboard.writeText(this.invite);
      notice.set('Invitation copied.');
    } catch {
      notice.set('Select the invitation link to copy it.');
    }
  }
  exit() {
    if (!window.confirm('End this group and remove all items?')) return;
    this.busy = true;
    this.http
      .delete(base + '/cart?version=' + this.group!.version)
      .pipe(finalize(() => (this.busy = false)))
      .subscribe({
        next: () => {
          sessionStorage.removeItem('invite-' + this.group!.id);
          sessionStorage.removeItem('twiggyGroup');
          this.group = undefined;
          this.basket.update();
        },
        error: () => {},
      });
  }
}
