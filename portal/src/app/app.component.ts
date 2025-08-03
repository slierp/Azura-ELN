import { Component } from '@angular/core';
import { RouterOutlet } from '@angular/router';
import { languages, buttonfields } from './app.enums';

@Component({
  selector: 'app-root',
  standalone: true,
  imports: [RouterOutlet],
  templateUrl: './app.component.html',
  styleUrl: './app.component.css'
})
export class AppComponent {
  title = 'portal';

  topBarActivelang: boolean = false;
  languages = languages;
  buttonfields = buttonfields;

  toggleTopBarLang() {
    this.topBarActivelang = !this.topBarActivelang;
  }
}
