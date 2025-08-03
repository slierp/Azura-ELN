import { Component } from '@angular/core';
import { RouterLink } from '@angular/router';
import { routefields, extrafields, formfields, buttonfields, apiresponses } from '../app.enums';

@Component({
  selector: 'app-error',
  standalone: true,
  imports: [RouterLink],
  templateUrl: './error.component.html',
  styleUrl: './error.component.css'
})
export class ErrorComponent {
  routefields = routefields;
  extrafields = extrafields;
  formfields = formfields;
  buttonfields = buttonfields;
  apiresponses = apiresponses;
}
