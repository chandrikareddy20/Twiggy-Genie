import { preview } from './preview';
import { map } from 'rxjs';
import { inject, Injectable, signal } from '@angular/core';
import { HttpClient, HttpInterceptorFn, HttpParams } from '@angular/common/http';
import { Router, CanActivateFn } from '@angular/router';
import { catchError, throwError, finalize, timer, exhaustMap, of } from 'rxjs';
import { environment } from './environment';
import { Profile, Restaurant, Dish, Catalog, Cart, Preview, Order, Thread } from './models';
export const base = environment.api,
  notice = signal('');
class Api {
  http = inject(HttpClient);
  get<T>(path: string) {
    return this.http.get<T>(base + path);
  }
  post<T>(path: string, data: unknown = {}) {
    return this.http.post<T>(base + path, data);
  }
}
@Injectable({ providedIn: 'root' })
export class Auth extends Api {
  router = inject(Router);
  token = signal(sessionStorage.getItem('jwt') || localStorage.getItem('jwt'));
  epoch = signal(0);
  login(data: unknown) {
    return this.post<{ token: string }>('/auth/login', data);
  }
  register(data: unknown) {
    return this.post<void>('/auth/register', data);
  }
  session(token: string, remember = false) {
    sessionStorage.removeItem('jwt');
    localStorage.removeItem('jwt');
    if (token) (remember ? localStorage : sessionStorage).setItem('jwt', token);
    this.token.set(token);
    this.epoch.update((n) => n + 1);
  }
  logout() {
    sessionStorage.removeItem('twiggyGroup');
    sessionStorage.removeItem('twiggyInvite');
    for (const key of Object.keys(sessionStorage))
      if (key.startsWith('invite-')) sessionStorage.removeItem(key);
    this.session('');
    this.router.navigateByUrl('/login');
  }
}
export const guard: CanActivateFn = (_, s) =>
  !!inject(Auth).token() ||
  inject(Router).createUrlTree(['/login'], { queryParams: { next: s.url } });
export const interceptor: HttpInterceptorFn = (req, next) => {
  const a = inject(Auth),
    token = a.token(),
    secure =
      (req.url === environment.chat ||
        req.url === environment.chat + '/stream' ||
        req.url.startsWith(base + '/')) &&
      !req.url.startsWith(base + '/auth/');
  return next(
    secure && token ? req.clone({ setHeaders: { Authorization: 'Bearer ' + token } }) : req,
  ).pipe(
    catchError((e) => {
      if (e.status === 401 && secure && token === a.token() && token) {
        a.logout();
        notice.set('Session expired. Please sign in again.');
      } else
        notice.set(
          e.error?.message ||
            (!e.status
              ? 'Cannot connect to the food service. Check your connection and API settings.'
              : 'Request failed. Please check your details and retry.'),
        );
      return throwError(() => e);
    }),
  );
};
@Injectable({ providedIn: 'root' })
export class Profiles extends Api {
  current = signal<Profile | null>(null);
  cities() {
    return this.get<string[]>('/cities');
  }
  load() {
    return this.get<Profile>('/profile');
  }
  save(data: unknown) {
    return this.http.put<Profile>(base + '/profile', data);
  }
}
@Injectable({ providedIn: 'root' })
export class Restaurants extends Api {
  search(filters: Record<string, string>) {
    if (preview)
      return this.http.get<Catalog>('/catalog.json').pipe(
        map((c) => {
          const f = filters;
          const matches = c.dishes.filter((d) => {
            const r = d.restaurant;
            return (
              (!f['q'] ||
                [d.name, r.name, r.location, r.cuisine]
                  .join(' ')
                  .toLowerCase()
                  .includes(f['q'].trim().toLowerCase())) &&
              (!f['cuisine'] || r.cuisine === f['cuisine']) &&
              (!f['spice'] || d.spice === f['spice']) &&
              (!f['maxPrice'] || d.price <= +f['maxPrice']) &&
              (!f['minRating'] || r.rating >= +f['minRating']) &&
              (!f['diet'] ||
                f['diet'] === 'Non-vegetarian' ||
                (f['diet'] === 'Jain'
                  ? d.jain && d.veg
                  : f['diet'] === 'Eggetarian'
                    ? d.vegType !== 'nonveg'
                    : d.veg))
            );
          });
          if (f['sort'] === 'Lowest price') matches.sort((a, b) => a.price - b.price);
          const restaurants = [
            ...new Map(matches.map((d) => [d.restaurant.id, d.restaurant])).values(),
          ];
          const featured = f['view'] === 'featured';
          return {
            restaurants: restaurants.slice(0, featured ? 8 : 120),
            dishes: matches.slice(0, featured ? 8 : 50),
            previous: [],
          };
        }),
      );
    return this.get<Catalog>(
      '/restaurants?' +
        new HttpParams({
          fromObject: Object.fromEntries(Object.entries(filters).filter(([, v]) => v)),
        }),
    );
  }
}
@Injectable({ providedIn: 'root' })
export class Menus extends Api {
  load(id: string) {
    if (preview)
      return this.http.get<Catalog>('/catalog.json').pipe(
        map((c) => {
          const restaurant = c.restaurants.find((r) => r.id === id);
          if (!restaurant) throw Error('Unknown restaurant');
          return { restaurant, dishes: c.dishes.filter((d) => d.restaurant.id === id) };
        }),
      );
    return this.get<{ restaurant: Restaurant; dishes: Dish[] }>(
      '/restaurants/' + encodeURIComponent(id) + '/menu',
    );
  }
}
@Injectable({ providedIn: 'root' })
export class Orders extends Api {
  history() {
    return this.get<{ orders: Order[]; favourites: Dish[] }>('/orders');
  }
  favourite(id: string) {
    return this.post<Dish[]>('/favourites/toggle', { dishId: id });
  }
  preview(version: string) {
    return this.post<Preview>('/orders/preview', { version });
  }
  confirm(p: Preview, extra: boolean) {
    return this.post<Order | { requiresExtraConfirmation: true }>('/orders/confirm', {
      approved: true,
      confirmationId: p.confirmationId,
      version: p.version,
      extraConfirmed: extra,
    });
  }
  cancel(id: string) {
    return this.post<Order>('/orders/' + encodeURIComponent(id) + '/cancel');
  }
}
@Injectable({ providedIn: 'root' })
export class Tracking extends Api {
  watch(id: string) {
    return timer(0, 10000).pipe(
      exhaustMap(() =>
        this.get<Order>('/orders/' + encodeURIComponent(id)).pipe(catchError(() => of(null))),
      ),
    );
  }
}
@Injectable({ providedIn: 'root' })
export class Basket extends Api {
  auth = inject(Auth);
  router = inject(Router);
  orders = inject(Orders);
  cart = signal<Cart | null>(null);
  preview = signal<Preview | null>(null);
  busy = signal(false);
  extra = signal(false);
  serial = 0;
  invalidate() {
    this.preview.set(null);
    this.extra.set(false);
  }
  reset() {
    this.serial++;
    this.cart.set(null);
    this.invalidate();
    this.busy.set(false);
  }
  qty(id: string) {
    return this.cart()?.items.find((i) => i.dish.id === id)?.quantity || 0;
  }
  update(path = '/cart', data?: unknown, redirect = false, requestPreview = false) {
    if (!this.auth.token()) {
      this.router.navigate(['/login'], { queryParams: { next: this.router.url } });
      return;
    }
    if (this.busy()) return;
    const n = ++this.serial;
    if (data) {
      this.invalidate();
      this.busy.set(true);
    }
    const call =
      data && path.startsWith('/cart?version=')
        ? this.http.delete<Cart>(base + path)
        : data
          ? this.post<Cart>(path, data)
          : this.get<Cart>(path);
    call
      .pipe(
        finalize(() => {
          if (n === this.serial) this.busy.set(false);
        }),
      )
      .subscribe({
        next: (c) => {
          if (n !== this.serial) return;
          if (c.version !== this.preview()?.version) this.invalidate();
          this.cart.set(c);
          if (requestPreview) this.review();
          if (redirect) this.router.navigateByUrl('/cart');
        },
        error: () => {
          if (n === this.serial) {
            this.invalidate();
            if (!data) this.cart.set(null);
          }
        },
      });
  }
  clear() {
    const c = this.cart();
    if (c && window.confirm('Remove every item from this cart?'))
      this.update('/cart?version=' + encodeURIComponent(c.version), {});
  }
  set(id: string, quantity: number) {
    this.update('/cart/items', { dishId: id, quantity, version: this.cart()?.version });
  }
  review() {
    const c = this.cart();
    if (!c?.items.length || c.errors.length || this.busy()) return;
    this.invalidate();
    this.busy.set(true);
    const n = ++this.serial;
    this.orders
      .preview(c.version)
      .pipe(
        finalize(() => {
          if (n === this.serial) this.busy.set(false);
        }),
      )
      .subscribe({
        next: (p) => {
          if (n !== this.serial) return;
          if (
            !p.confirmationId ||
            !p.text ||
            p.version !== c.version ||
            !(Date.parse(p.expiresAt) > Date.now()) ||
            !Number.isFinite(p.total)
          ) {
            notice.set('Invalid or expired preview. Refresh your cart.');
            return;
          }
          this.preview.set(p);
        },
        error: () => {},
      });
  }
  place() {
    const p = this.preview();
    if (!p || this.busy()) return;
    if (p.version !== this.cart()?.version || !(Date.parse(p.expiresAt) > Date.now())) {
      this.invalidate();
      notice.set('Request a fresh preview.');
      return;
    }

    this.busy.set(true);
    const n = ++this.serial;
    this.orders.confirm(p, this.extra()).subscribe({
      next: (o) => {
        if (n !== this.serial) return;
        if ('requiresExtraConfirmation' in o) {
          this.busy.set(false);
          this.extra.set(true);
          return;
        }
        this.reset();
        this.router.navigate(['/track', o.id]);
      },
      error: () => {
        if (n === this.serial) {
          this.reset();
          this.update();
          notice.set(
            'Confirmation failed. Check order history before retrying with a fresh preview.',
          );
        }
      },
    });
  }
}
@Injectable({ providedIn: 'root' })
export class Genie extends Api {
  threads() {
    return this.http.get<Thread[]>(environment.chat);
  }
  stream(threadId: string | null, message: string, requestId: string, replyTo: string | null) {
    return this.http.post(
      environment.chat + '/stream',
      { threadId, message, requestId, replyTo },
      { observe: 'events', responseType: 'text', reportProgress: true },
    );
  }
}
