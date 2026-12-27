import { preview } from './preview';
import { Component, inject } from '@angular/core';
import { ActivatedRoute, RouterLink, Router } from '@angular/router';
import { FormBuilder, ReactiveFormsModule } from '@angular/forms';
import { Restaurants, Menus, Profiles } from './api';
import { Dish, Restaurant } from './models';
import { DishCard, RestaurantCard } from './cards';
import { Subscription } from 'rxjs';
@Component({
  imports: [RouterLink, ReactiveFormsModule, DishCard, RestaurantCard],
  templateUrl: 'explore.html',
})
export class Explore {
  preview = preview;
  route = inject(ActivatedRoute);
  router = inject(Router);
  api = inject(Restaurants);
  menus = inject(Menus);
  profiles = inject(Profiles);
  path = this.route.snapshot.routeConfig?.path;
  landing = !this.path;
  home = this.path === 'home';
  id = this.route.snapshot.params['id'];
  categories = ['Dosa', 'Biryani', 'Noodles', 'Paneer', 'Salad', 'Desserts'];

  filters: Record<string, string[]> = {
    cuisine: [
      'South Indian',
      'North Indian',
      'Chinese',
      'Desserts',
      'Biryani',
      'Street Food',
      'Seafood',
      'Healthy',
    ],
    diet: ['Vegetarian', 'Non-vegetarian', 'Jain', 'Eggetarian'],
    spice: ['Mild', 'Medium', 'Hot'],
    maxPrice: ['200', '300', '500', '1000'],
    minRating: ['3', '4', '4.5'],
    maxEta: ['20', '30', '45'],
    sort: ['Rating', 'Fastest', 'Lowest price'],
  };
  labels: Record<string, string> = {
    maxPrice: 'Max ₹',
    minRating: 'Rating ≥',
    maxEta: 'Minutes ≤',
    sort: 'Sort by',
  };
  form = inject(FormBuilder).nonNullable.group({
    q: '',
    cuisine: '',
    diet: '',
    spice: '',
    maxPrice: '',
    minRating: '',
    maxEta: '',
    sort: '',
  });
  restaurants: Restaurant[] = [];
  dishes: Dish[] = [];
  get freshHome() {
    return this.home && !Object.values(this.form.getRawValue()).some(Boolean);
  }
  restaurant?: Restaurant;
  loading = true;
  failed = false;
  sub?: Subscription;
  params = this.route.queryParams.subscribe((p) => {
    this.form.reset();
    this.form.patchValue(p);
    this.load();
  });
  ngOnDestroy() {
    this.params.unsubscribe();
    this.sub?.unsubscribe();
  }
  search(q?: string) {
    if (q) this.form.controls.q.setValue(q);
    this.router.navigate([this.home ? '/home' : '/restaurants'], {
      queryParams: Object.fromEntries(Object.entries(this.form.getRawValue()).filter(([, v]) => v)),
    });
  }
  load() {
    this.sub?.unsubscribe();
    this.loading = true;
    this.failed = false;
    const error = () => {
      this.failed = true;
      this.loading = false;
    };
    if (this.id)
      this.sub = this.menus.load(this.id).subscribe({
        next: (m) => {
          this.restaurant = m.restaurant;
          this.dishes = m.dishes;
          this.loading = false;
        },
        error,
      });
    else
      this.sub = this.api
        .search({
          ...this.form.getRawValue(),
          view: this.home ? 'dashboard' : this.path || 'featured',
          ...(this.home ? { limit: this.freshHome ? '1' : '8' } : {}),
        })
        .subscribe({
          next: (c) => {
            this.restaurants = c.restaurants;
            this.dishes = this.freshHome ? [] : c.dishes;
            this.loading = false;
          },
          error,
        });
  }
  keys = Object.keys(this.filters).filter((k) => !preview || k !== 'maxEta');
  constructor() {
    if (preview) this.filters['sort'] = ['Rating', 'Lowest price'];
  }
}
