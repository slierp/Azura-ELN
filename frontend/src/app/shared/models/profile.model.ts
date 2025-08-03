export class Profile {
  id: number = 0;
  name: string = '';
  email: string = '';
  is_active: boolean = true;
  is_staff: boolean = false;
  is_superuser: boolean = false;
  email_verified: boolean = false;
  restrict_access: boolean = false;
  runsheet_access: number = 0;
}
