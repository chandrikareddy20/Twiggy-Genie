import { writeFileSync } from 'node:fs';
function origin(key) {
  const value = new URL(process.env[key]);
  if (value.protocol !== 'https:' || value.href !== value.origin + '/')
    throw Error(key + ' must be an HTTPS origin');
  return value.origin;
}
const config = {
  api: origin('COMMERCE_ORIGIN') + '/api',
  chat: origin('GENIE_ORIGIN') + '/api/chat',
};
writeFileSync(
  'src/app/environment.ts',
  'export const environment = ' + JSON.stringify(config) + ';\n',
);
