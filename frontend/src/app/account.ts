import { Component, inject } from '@angular/core';
import { FormBuilder, ReactiveFormsModule, Validators } from '@angular/forms';
import { ActivatedRoute, Router, RouterLink } from '@angular/router';
import { Auth, Profiles, Basket, notice } from './api';
import { finalize } from 'rxjs';
@Component({ imports: [ReactiveFormsModule, RouterLink], templateUrl: 'account.html' })
export class Account {
  route = inject(ActivatedRoute);
  router = inject(Router);
  auth = inject(Auth);
  profiles = inject(Profiles);
  basket = inject(Basket);
  page = this.route.snapshot.routeConfig?.path;
  login = this.page === 'login';
  register = this.page === 'register';
  edit = !this.login && !this.register;
  cities: string[] = [];
  show = false;
  busy = false;
  ready = !this.edit;
  success = '';
  fb = inject(FormBuilder);
  required = Validators.required;
  form = this.fb.group({
    name: ['', this.login ? [] : [Validators.pattern(/\S/), this.required]],
    email: ['', this.edit ? [] : [Validators.email, this.required]],
    password: ['', this.edit ? [] : [this.required, Validators.minLength(this.register ? 8 : 1)]],
    confirm: ['', this.register ? this.required : []],
    remember: false,
    city: ['', this.login ? [] : this.required],
    address: ['', this.edit ? this.required : []],
    latitude: [null as number | null, [Validators.min(-90), Validators.max(90)]],
    longitude: [null as number | null, [Validators.min(-180), Validators.max(180)]],
    diet: ['', this.edit ? this.required : []],
    allergies: '',
    budget: [300, [Validators.min(1), this.required]],
    spice: 'Medium',
    cuisines: '',
    language: 'English',
    notifications: false,
  });
  constructor() {
    if (!this.edit && this.auth.token()) {
      this.router.navigateByUrl('/home');
      return;
    }
    if (!this.login) this.load();
  }
  load() {
    this.profiles.cities().subscribe({ next: (c) => (this.cities = c), error: () => {} });
    if (this.edit)
      this.profiles.load().subscribe({
        next: (p) => {
          this.form.patchValue({
            ...p,
            allergies: p.allergies.join(', '),
            cuisines: p.cuisines.join(', '),
          });
          this.ready = true;
        },
        error: () => {},
      });
  }
  save() {
    this.form.markAllAsTouched();
    this.success = '';
    const { email, password, confirm, remember, allergies, cuisines, ...p } =
      this.form.getRawValue();
    if (this.busy || this.form.invalid || !this.ready || (this.register && password !== confirm))
      return;
    this.busy = true;
    notice.set('');
    const done = () => (this.busy = false),
      error = () => {};
    if (this.login)
      this.auth
        .login({ email, password })
        .pipe(finalize(done))
        .subscribe({
          next: (r) => {
            this.auth.session(r.token, !!remember);
            const next = this.route.snapshot.queryParams['next'];
            this.router.navigateByUrl(
              /^\/(group|genie|orders|cart|home|menu|restaurants|profile|settings|track|confirm)([/?]|$)/.test(
                next,
              )
                ? next
                : '/home',
            );
          },
          error,
        });
    else if (this.register)
      this.auth
        .register({ email, password, name: p.name, city: p.city })
        .pipe(finalize(done))
        .subscribe({
          next: () => {
            this.success = 'Registration complete. Log in to set up your profile.';
          },
          error,
        });
    else {
      const list = (s: string | null) =>
        s
          ?.split(',')
          .map((x) => x.trim())
          .filter(Boolean) || [];
      this.profiles
        .save({ ...p, allergies: list(allergies), cuisines: list(cuisines) })
        .pipe(finalize(done))
        .subscribe({
          next: (r) => {
            this.profiles.current.set(r);
            this.basket.invalidate();
            this.basket.update();
            this.success = 'Preferences saved.';
          },
          error,
        });
    }
  }
}
