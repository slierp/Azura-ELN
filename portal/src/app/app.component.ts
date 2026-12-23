import { Component, ChangeDetectionStrategy } from '@angular/core';
import { RouterOutlet } from '@angular/router';
import { buttonfields, uifields } from './app.enums';
import { LanguageService, LanguageLink } from './core/language.service';

@Component({
    selector: 'app-root',
    imports: [RouterOutlet],
    templateUrl: './app.component.html',
    changeDetection: ChangeDetectionStrategy.Eager,
    styleUrl: './app.component.css'
})
export class AppComponent {
  title = 'portal';

  topBarActivelang: boolean = false;
  buttonfields = buttonfields;
  uifields = uifields;

  /** Language-switch links (code, endonym, URL, is_current) — single source of
   *  truth is `LanguageService` (prompt 03, section D). */
  readonly language_links: LanguageLink[];

  constructor(languageService: LanguageService) {
    this.language_links = languageService.language_links();
  }

  toggleTopBarLang() {
    this.topBarActivelang = !this.topBarActivelang;
  }
}
