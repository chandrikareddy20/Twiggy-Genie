import { writeFileSync } from 'node:fs';
const response = await fetch('http://127.0.0.1:8080/api/restaurants?limit=3000');
if (!response.ok) throw Error('Start the local Commerce service before exporting public menus.');
const { restaurants, dishes } = await response.json();
if (!restaurants.length || !dishes.length) throw Error('Empty catalog');
const dir = 'dist/frontend/browser/';
writeFileSync(dir + 'catalog.json', JSON.stringify({ restaurants, dishes, previous: [] }));
writeFileSync(dir + '_redirects', '/* /index.html 200\n');
writeFileSync(
  dir + '_headers',
  '/*\n  X-Content-Type-Options: nosniff\n  Referrer-Policy: strict-origin-when-cross-origin\n  X-Frame-Options: DENY\n',
);
console.log('Public catalog:', restaurants.length, dishes.length);
