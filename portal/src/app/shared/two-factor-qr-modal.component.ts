import { Component, Input, Output, EventEmitter, Inject, PLATFORM_ID, AfterViewInit, ElementRef, OnDestroy, ChangeDetectionStrategy } from '@angular/core';
import { isPlatformBrowser } from '@angular/common';
import { QrCodeModule } from 'ng-qrcode';
import { FontAwesomeModule } from '@fortawesome/angular-fontawesome';
import { faCopy, faCheck, faTimes } from '@fortawesome/free-solid-svg-icons';
import { faGooglePlay, faAppStore } from '@fortawesome/free-brands-svg-icons';
import { apiresponses, uifields } from '../app.enums';
import { COPY_CONFIRM_MS } from '../app.constants';
import { ClipboardService } from './clipboard.service';

/**
 * Shared two-factor (TOTP) QR enrolment modal (prompt 03, section A).
 *
 * Extracted from the duplicated `qrcode_mode` blocks of `RegisterComponent` and
 * `ResetComponent` (the latter previously inherited this UI by extending the
 * register component). The parent owns the flow; this component only displays
 * the QR code, offers the secret for copying, links to authenticator apps and
 * emits `closed` when the user dismisses the modal.
 *
 * Accessibility (prompt 03, section F): `role="dialog"` + `aria-modal`, an
 * `aria-label` on the QR graphic, labelled close buttons and initial focus
 * moved into the dialog (browser only).
 */
@Component({
    selector: 'app-two-factor-qr-modal',
    imports: [QrCodeModule, FontAwesomeModule],
    templateUrl: './two-factor-qr-modal.component.html',
    changeDetection: ChangeDetectionStrategy.Eager,
    styleUrl: './two-factor-qr-modal.component.css'
})
export class TwoFactorQrModalComponent implements AfterViewInit, OnDestroy {
  faCopy = faCopy;
  faCheck = faCheck;
  faTimes = faTimes;
  faGooglePlay = faGooglePlay;
  faAppStore = faAppStore;

  apiresponses = apiresponses;
  uifields = uifields;

  /** Authenticator app URL rendered as a QR code. */
  @Input({ required: true }) qrcode: string = 'otpauth://';
  /** Raw TOTP secret shown below the QR code and copied by the copy button. */
  @Input({ required: true }) qrcodeCopyText: string = '-';
  /**
   * Confirmation banner shown at the top of the dialog. The parent supplies the
   * message that matches its own flow: `apiresponses.register_success` for
   * sign-up, `apiresponses.reset_success` for a password reset (the modal used
   * to hardcode the register text for both).
   */
  @Input() successMessage: string = apiresponses.register_success;

  /** Emitted when the user dismisses the modal (close button / backdrop / ESC). */
  @Output() closed = new EventEmitter<void>();

  text_copy_confirm: boolean = false;

  private timers = new Set<ReturnType<typeof setTimeout>>();

  constructor(
    private clipboardService: ClipboardService,
    private el: ElementRef<HTMLElement>,
    @Inject(PLATFORM_ID) private platformId: object,
  ) {}

  /** Authenticator-app store links (kept here so both parents share one source). */
  readonly google_play_url = 'https://play.google.com/store/apps/details?id=com.google.android.apps.authenticator2';
  readonly app_store_url = 'https://apps.apple.com/nl/app/microsoft-authenticator/id983156458';

  ngOnInit(): void {}

  ngAfterViewInit(): void {
    // Basic focus handling: move focus into the dialog when it opens (browser only).
    if (isPlatformBrowser(this.platformId)) {
      this.el.nativeElement.querySelector<HTMLElement>('.modal-content')?.focus();
    }
  }

  on_copy(): void {
    if (this.clipboardService.copy_text(this.qrcodeCopyText)) {
      this.text_copy_confirm = true;
      this.timers.add(setTimeout(() => { this.text_copy_confirm = false; }, COPY_CONFIRM_MS));
    }
  }

  on_go_to_link(url: string): void {
    this.clipboardService.go_to_link(url);
  }

  on_close(): void {
    this.closed.emit();
  }

  on_keydown(event: Event): void {
    if ((event as KeyboardEvent).key === 'Escape') {
      this.on_close();
    }
  }

  ngOnDestroy(): void {
    this.timers.forEach((id) => clearTimeout(id));
    this.timers.clear();
  }
}