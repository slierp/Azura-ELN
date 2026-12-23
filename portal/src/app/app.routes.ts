import { Routes } from '@angular/router';

import { RegisterComponent } from './register/register.component';
import { LoginComponent } from './login/login.component';
import { ResetComponent } from './reset/reset.component';
import { ResetRequestComponent } from './reset-request/reset-request.component';
import { ErrorComponent } from './error/error.component';

import { routefields } from './app.enums';

let azura: string = 'AZURA ' + routefields.portal + ' - ';

export const routes: Routes = [
    { path: '', pathMatch: 'full', loadComponent: () => import('./login/login.component').then(m => m.LoginComponent), title: azura + routefields.login },
    { path: ':id/:token', pathMatch: 'full', loadComponent: () => import('./reset/reset.component').then(m => m.ResetComponent), title: azura + routefields.passw_reset }, // having a separate reset function does not work due to SPA
    { path: 'sign-up', pathMatch: 'full', loadComponent: () => import('./register/register.component').then(m => m.RegisterComponent), title: azura + routefields.signup },
    { path: 'login', pathMatch: 'full', loadComponent: () => import('./login/login.component').then(m => m.LoginComponent), title: azura + routefields.login },
    { path: 'reset-request', pathMatch: 'full', loadComponent: () => import('./reset-request/reset-request.component').then(m => m.ResetRequestComponent), title: azura + routefields.passw_reset_request },
    { path: '**', loadComponent: () => import('./error/error.component').then(m => m.ErrorComponent), title: azura + routefields.error },
];