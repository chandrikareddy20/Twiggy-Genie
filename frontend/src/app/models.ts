export interface Profile {
  name: string;
  address: string;
  city: string;
  latitude: number | null;
  longitude: number | null;
  diet: string;
  allergies: string[];
  budget: number;
  spice: string;
  cuisines: string[];
  language: string;
  notifications: boolean;
}
export interface Restaurant {
  id: string;
  name: string;
  image: string;
  cuisine: string;
  rating: number;
  eta: number | null;
  priceRange: string;
  open: boolean;
  location: string;
}
export interface Dish {
  id: string;
  restaurant: Restaurant;
  name: string;
  image: string;
  description: string;
  price: number;
  rating?: number;
  veg: boolean;
  vegType: string;
  jain: boolean;
  spice: string;
  allergens: string[];
  minutes: number;
  available: boolean;
  warnings: string[];
}
export interface Catalog {
  restaurants: Restaurant[];
  dishes: Dish[];
  previous: Dish[];
}
export interface Line {
  dish: Dish;
  quantity: number;
}
export interface Cart {
  version: string;
  items: Line[];
  subtotal: number;
  delivery: number;
  fees: number;
  total: number;
  budget: number;
  errors: string[];
  dietStatus: string;
  allergenStatus: string;
}
export interface Preview {
  confirmationId: string;
  expiresAt: string;
  version: string;
  restaurant: string;
  address: string;
  items: Line[];
  total: number;
  eta: number | null;
  text: string;
}
export interface Order {
  id: string;
  restaurant: string;
  address: string;
  items: Line[];
  total: number;
  eta: number | null;
  status: string;
  cancellable: boolean;
  createdAt: string;
}
export interface Message {
  role: 'user' | 'assistant';
  text: string;
  tools?: string[];
  orderId?: string;
  dishes?: Dish[];
}
export interface Thread {
  id: string;
  title: string;
  messages: Message[];
}
