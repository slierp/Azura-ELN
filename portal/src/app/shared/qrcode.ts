/**
 * Helpers for the two-factor QR enrolment flow (prompt 03, section A).
 * Previously duplicated verbatim in `RegisterComponent` and `ResetComponent`.
 */

/**
 * Extract the raw TOTP secret from an `otpauth://totp/...?secret=XXXX&issuer=...`
 * URL. Returns an empty string when no `secret` parameter is present.
 */
export function extract_qr_secret(otp_auth_url: string): string {
  const secretIndex = otp_auth_url.indexOf('secret');
  if (secretIndex === -1) {
    return '';
  }
  return otp_auth_url.substring(secretIndex + 7).replace('&issuer=Azura', '');
}