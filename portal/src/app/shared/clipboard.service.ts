import { Injectable, Inject, DOCUMENT, PLATFORM_ID } from '@angular/core';
import { isPlatformBrowser } from '@angular/common';

/**
 * Clipboard / external-link helpers (prompt 03, section A).
 *
 * Extracted from `RegisterComponent` (which `ResetComponent` used to inherit) so
 * both the shared QR modal and any future component can reuse them. All browser
 * access is guarded with `isPlatformBrowser` so the service is SSR/prerender safe.
 */
@Injectable({ providedIn: 'root' })
export class ClipboardService {
  constructor(
    @Inject(DOCUMENT) private doc: Document,
    @Inject(PLATFORM_ID) private platformId: object,
  ) {}

  /**
   * Copy `text` to the clipboard. Uses the modern Clipboard API when available
   * and falls back to a hidden-textarea + `execCommand('copy')` otherwise.
   * Returns false outside the browser (no-op under SSR).
   */
  copy_text(text: string): boolean {
    if (!isPlatformBrowser(this.platformId)) {
      return false;
    }

    if (navigator.clipboard) {
      navigator.clipboard.writeText(text);
      return true;
    }

    // Deprecated fallback for browsers without the Clipboard API.
    const selBox = this.doc.createElement('textarea');
    selBox.style.position = 'fixed';
    selBox.style.left = '0';
    selBox.style.top = '0';
    selBox.style.opacity = '0';
    selBox.value = text;
    this.doc.body.appendChild(selBox);
    selBox.focus();
    selBox.select();
    this.doc.execCommand('copy');
    this.doc.body.removeChild(selBox);
    return true;
  }

  /** Open `url` in a new browser tab (no-op outside the browser). */
  go_to_link(url: string): void {
    if (isPlatformBrowser(this.platformId) && this.doc.defaultView) {
      this.doc.defaultView.open(url, '_blank');
    }
  }
}