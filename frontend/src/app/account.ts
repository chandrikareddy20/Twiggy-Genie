import { Component, ElementRef, inject } from '@angular/core';
import { FormBuilder, ReactiveFormsModule, Validators } from '@angular/forms';
import { ActivatedRoute, Router, RouterLink } from '@angular/router';
import { Auth, Profiles, Basket, notice } from './api';
import { DeliveryMap } from './delivery-map';
import { finalize } from 'rxjs';
@Component({ imports: [ReactiveFormsModule, RouterLink, DeliveryMap], templateUrl: 'account.html' })
export class Account {
  host: ElementRef<HTMLElement> = inject(ElementRef);

  route = inject(ActivatedRoute);
  mapOpen = this.route.snapshot.fragment === 'delivery';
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
  locationBusy = false;
  locationError = '';
  ready = !this.edit;
  success = '';
  fb = inject(FormBuilder);
  required = Validators.required;
  form = this.fb.group({
    name: [
      '',
      this.login ? [] : [Validators.pattern(/\S/), Validators.maxLength(150), this.required],
    ],
    email: ['', this.edit ? [] : [Validators.email, this.required]],
    password: [
      '',
      this.edit ? [] : [this.required, Validators.minLength(8), Validators.maxLength(256)],
    ],
    confirm: ['', this.register ? this.required : []],
    remember: false,
    city: ['', this.login ? [] : this.required],
    address: ['', Validators.maxLength(500)],
    latitude: [null as number | null, [Validators.min(-90), Validators.max(90)]],
    longitude: [null as number | null, [Validators.min(-180), Validators.max(180)]],
    diet: ['', this.edit ? this.required : []],
    allergies: '',
    budget: [
      300,
      [Validators.min(1), Validators.max(1000000), Validators.pattern(/^\d+$/), this.required],
    ],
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
  setPoint(point: { latitude: number; longitude: number }) {
    this.form.patchValue(point);
    this.locationError = '';
    this.success = '';
  }
  useCurrentLocation() {
    this.locationError = '';
    if (!navigator.geolocation) {
      this.locationError = 'Location is not supported by this browser.';
      return;
    }
    this.locationBusy = true;
    navigator.geolocation.getCurrentPosition(
      ({ coords }) => {
        this.setPoint({ latitude: coords.latitude, longitude: coords.longitude });
        this.mapOpen = true;
        this.locationBusy = false;
      },
      (error) => {
        this.locationError =
          error.code === error.PERMISSION_DENIED
            ? 'Location permission was denied. You can enter coordinates manually.'
            : 'Could not get your location. Try again or enter coordinates manually.';
        this.locationBusy = false;
      },
      { enableHighAccuracy: false, timeout: 10000, maximumAge: 60000 },
    );
  }
  invalid(name: keyof typeof this.form.controls) {
    const field = this.form.controls[name];
    return field.touched && field.invalid;
  }
  get missingCoordinate() {
    const { latitude, longitude } = this.form.getRawValue();
    return (latitude == null) !== (longitude == null);
  }
  save() {
    if (this.busy || !this.ready) return;
    this.form.markAllAsTouched();
    this.success = '';
    const { email, password, confirm, remember, allergies, cuisines, ...p } =
      this.form.getRawValue();
    const mismatch = this.register && password !== confirm;
    if (this.form.invalid || mismatch || this.missingCoordinate) {
      const target = Array.from(
        this.host.nativeElement.querySelectorAll<HTMLElement>('[formControlName]'),
      ).find((el) => {
        const name = el.getAttribute('formControlName')!;
        return (
          this.form.get(name)?.invalid ||
          (name === 'confirm' && mismatch) ||
          (this.missingCoordinate && name === (p.latitude == null ? 'latitude' : 'longitude'))
        );
      });
      target?.focus();
      return;
    }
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
              /^\/(group|genie|orders|cart|menu|restaurants|profile|settings|track|confirm)([/?]|$)/.test(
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
