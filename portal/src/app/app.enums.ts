export const languages = {
  'en': 'English',
  'nl': 'Nederlands',
  'de': 'Deutsch',
  'fr': 'Français',
  'it': 'Italiano',
  'es': 'Español',
  'pt': 'Português',
};

export const routefields = {
  'portal': $localize`portal`,
  'login': $localize`Login`,
  'passw_reset': $localize`Password reset`,
  'signup': $localize`Sign up`,
  'passw_reset_request': $localize`Password reset request`,
  'error': $localize`Error`,
};

export const extrafields = {
  'passw_req': $localize`Password requirements`,
  'passw_req1': $localize`At least 9 characters consisting of letters, numbers or special symbols`,
  'passw_req2': $localize`Not in list of 20000 commonly used passwords`,
  'passw_req3': $localize`No similarity to other inputs`,
  'passw_req4': $localize`Not entirely numeric`,
  'error_page': $localize`You have reached an error page. Please click on the button below to return to the home page.`,
};

export const formfields = {
  'email': $localize`Email address`,
  'passw': $localize`Password`,
  'again': $localize`again`,
  'email_req': $localize`Email address is required`,
  'email_inv': $localize`Email address is invalid`,
  'passw_req': $localize`Password is required`,
  'tag': $localize`User tag`,
  'tag_req': $localize`User tag is required`,
  'hint': $localize`Hint`,
  'right_click': $localize`Right-click to get a password suggestion from your browser`,
  'otp_title': $localize`Two-factor authentication`,
  'otp_subtitle': $localize`Please enter verification code from the authenticator app`,
  'otp_req': $localize`Verification code is required`,
  'otp_min': $localize`Verification code has 6 characters`,
  'otp_max': $localize`Verification code has 6 characters`,
  'auto_login': $localize`Automatic login`,
};

export const buttonfields = {
  'login': $localize`Login`,
  'signup': $localize`Sign up as new user`,
  'reset': $localize`Reset password`,
  'login_exist': $localize`Login as existing user`,
  'send': $localize`Send request`,
  'click_here': $localize`Click here`,
  'back': $localize`Go back`,
  'cancel': $localize`Cancel`,
};

export const apiresponses = {
  'error': $localize`Error`,
  'invalid': $localize`Invalid input field(s)`,
  'noresponse': $localize`No response from server`,
  'login_success': $localize`Login was successful. If you are not redirected then please click on the button.`,
  'register_success': $localize`Your account was created and will be reviewed by an administrator. A confirmation email was sent to you.`,
  'request_success': $localize`An email was sent to you with a link to reset your password`,
  'credentials': $localize`Invalid password reset credentials`,
  'identical': $localize`Passwords are not identical`,
  'reset_success': $localize`Your password was reset successfully`,
  'qrcode': $localize`Please use the QR code below to activate two-factor authentication, by using an authenticator app.`,
};

// Accessibility labels and non-visual UI strings (prompt 03, sections A & F).
export const uifields = {
  'close': $localize`Close`,
  'copy_secret': $localize`Copy the two-factor secret to the clipboard`,
  'copied': $localize`Secret copied to clipboard`,
  'qrcode': $localize`QR code containing the two-factor authentication secret`,
  'open_google_play': $localize`Open Google Play in a new tab`,
  'open_app_store': $localize`Open the Apple App Store in a new tab`,
  'language': $localize`Language`,
  'qr_dialog': $localize`Two-factor authentication setup`,
  'show_password': $localize`Show password`,
  'hide_password': $localize`Hide password`,
};
