import { preview } from './preview';
import { Component, Input, inject } from '@angular/core';
import { RouterLink } from '@angular/router';
import { Basket, Profiles } from './api';
import { Dish, Restaurant } from './models';
@Component({
  selector: 'quantity',
  template: `<div class="qty row">
    <button aria-label="Decrease quantity" [disabled]="b.busy()" (click)="b.set(id, count - 1)">
      −</button
    >{{ count
    }}<button aria-label="Increase quantity" [disabled]="b.busy()" (click)="b.set(id, count + 1)">
      +
    </button>
  </div>`,
})
export class Quantity {
  @Input() id = '';
  @Input() count = 0;
  b = inject(Basket);
}
@Component({
  selector: 'restaurant-card',
  imports: [RouterLink],
  template: `<article class="card">
    <img [src]="r.image" [alt]="r.name" />
    <section>
      <div class="row">
        <h3>{{ r.name }}</h3>
        <strong>★ {{ r.rating }}</strong>
      </div>
      {{ r.cuisine }} · {{ r.priceRange }}
      <p>{{ r.location }} · {{ r.eta == null ? 'ETA unavailable' : r.eta + ' min' }}</p>
      <div class="row">
        <b [class.warn]="!r.open">{{ r.open ? 'Open now' : 'Closed' }}</b><a
          class="btn light"
          [routerLink]="['/menu', r.id]"
          >View menu →</a
        >
      </div>
    </section>
  </article>`,
})
export class RestaurantCard {
  @Input() r!: Restaurant;
}
@Component({
  selector: 'dish-card',
  imports: [Quantity, RouterLink],
  template: `<article class="card">
    <img [src]="d.image" [alt]="d.name" />
    <section>
      <a [routerLink]="['/menu', d.restaurant.id]"
        >{{ d.restaurant.name }} ·
        {{ d.restaurant.eta == null ? 'ETA unavailable' : d.restaurant.eta + ' min' }}</a
      >
      <h3>
        {{ d.name }}
        @if (d.rating) {
          ★ {{ d.rating }}
        }
      </h3>
      <small [class.warn]="!d.veg"
        >● {{ d.veg ? 'Veg' : 'Non-veg' }} {{ d.jain ? '· Jain friendly' : '' }}</small
      >
      · {{ d.spice }} · {{ d.minutes }} min prep
      <p>{{ d.description }}</p>
      <small>Declared allergens · {{ d.allergens.join(', ') || 'None declared' }}</small>
      @for (w of warnings(); track $index) {
        <p class="warn">⚠ {{ w }}</p>
      }
      <div class="row price">
        <b>₹{{ d.price }}</b>
        @if (preview) {
          <small>{{ d.available ? 'Menu price' : 'Unavailable' }}</small>
        } @else if (b.qty(d.id)) {
          <quantity [id]="d.id" [count]="b.qty(d.id)" /><a class="btn light" routerLink="/confirm"
            >Order now →</a
          >
        } @else {
          <button
            [disabled]="b.busy() || !d.available || !d.restaurant.open || !!d.warnings.length"
            (click)="b.set(d.id, 1)"
          >
            {{ !d.restaurant.open ? 'Closed' : d.available ? 'Add to cart +' : 'Unavailable' }}
          </button>
        }
      </div>
    </section>
  </article>`,
})
export class DishCard {
  preview = preview;
  @Input() d!: Dish;
  b = inject(Basket);
  profiles = inject(Profiles);
  warnings() {
    const p = this.profiles.current(),
      d = this.d,
      // Keep the server's warning visible while the profile is being reloaded
      // after login. Once loaded, recompute it to avoid stale diet warnings.
      w = d.warnings.map((warning) =>
        warning.toLowerCase() === 'diet conflict' ? 'Conflicts with your diet' : warning,
      );
    if (p) {
      for (let i = w.length - 1; i >= 0; i--)
        if (w[i].toLowerCase() === 'conflicts with your diet') w.splice(i, 1);
      const diet = p.diet.toLowerCase();
      const dietConflict =
        ((diet === 'vegetarian' || diet === 'veg') && !d.veg) ||
        (diet === 'jain' && !d.jain) ||
        (diet === 'eggetarian' && d.vegType === 'nonveg');
      if (dietConflict) {
        w.push('Conflicts with your diet');
      }
      for (const a of d.allergens) {
        const declared = w.some(
          (warning) =>
            warning.toLowerCase().includes('allergen') &&
            warning.toLowerCase().includes(a.toLowerCase()),
        );
        if (!declared && p.allergies.some((x) => x.toLowerCase() === a.toLowerCase()))
          w.push('Allergy conflict · ' + a);
      }
    }
    return w;
  }
}
