import { environmentCore } from './app.environment.core'
const _environment = environmentCore;
_environment.STATIC = true;
export const environment = _environment;