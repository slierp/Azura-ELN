export class UserProfile {
  id: number = 0;
  name: string = '';
  email: string = '';
  is_active: boolean = true;
  is_staff: boolean = false;
  last_login: string = '1990-01-01T00:00:00';
  is_superuser: boolean = false;
  first_name: string = '';
  last_name: string = '';
  date_joined: string = '1990-01-01T00:00:00';
  username: string = '';
  groups: string = '';
  user_permissions: string = '';
  profile_picture: string = '';
  restrict_access: boolean = false;
  runsheet_access: number = 0;
}
