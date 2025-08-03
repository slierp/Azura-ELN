import { Routes } from '@angular/router';

import { RegisterComponent } from './register/register.component';
import { LoginComponent } from './login/login.component';
import { ResetComponent } from './reset/reset.component';
import { ResetRequestComponent } from './reset-request/reset-request.component';
import { ErrorComponent } from './error/error.component';

import { routefields } from './app.enums';

let azura: string = 'AZURA ' + routefields.portal + ' - ';

export const routes: Routes = [
    { path: '', redirectTo: 'login/.', pathMatch: 'full' },
    { path: ':id/:token/.', title: azura + routefields.passw_reset, component: ResetComponent }, // having a separate reset function does not work due to SPA
    { path: 'sign-up/.', title: azura + routefields.signup, component: RegisterComponent },
    { path: 'login/.', title: azura + routefields.login, component: LoginComponent },
    { path: 'reset-request/.', title: azura + routefields.passw_reset_request, component: ResetRequestComponent },
    { path: '**', title: azura + routefields.error, component: ErrorComponent },
];