import { preview } from './preview';
import { Routes } from '@angular/router';
import { guard } from './api';
import { Explore } from './explore';
import { Account } from './account';
import { Checkout, History, Track } from './orders';
import { GroupPage } from './group';
import { Chat } from './chat';
export const routes: Routes = [
  ...['', 'restaurants', 'menu/:id'].map((path) => ({ path, component: Explore })),
  ...(preview ? [{ path: '**', redirectTo: '' }] : []),
  ...['login', 'register'].map((path) => ({ path, component: Account })),
  { path: 'home', component: Explore, canActivate: [guard] },
  ...['settings', 'profile'].map((path) => ({ path, component: Account, canActivate: [guard] })),
  ...['cart', 'confirm'].map((path) => ({ path, component: Checkout, canActivate: [guard] })),
  { path: 'group', component: GroupPage },
  { path: 'genie', component: Chat, canActivate: [guard] },
  { path: 'orders', component: History, canActivate: [guard] },
  { path: 'track/:id', component: Track, canActivate: [guard] },
  { path: '**', redirectTo: '' },
];
