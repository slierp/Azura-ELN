import { Component } from '@angular/core';
import { navfields } from '../../app.enums'
import { extrafields } from './error.enums'
import { PageHeaderComponent } from '../page-header/page-header.component';

@Component({
  selector: 'app-error',
  standalone: true,
  imports: [PageHeaderComponent],
  templateUrl: './error.component.html',
  styleUrl: './error.component.css'
})
export class ErrorComponent {
  navfields = navfields;
  extrafields = extrafields;

  page_section: string = 'other';
  page_component: string = 'error';  
  page_privileges: number = 0;
}
