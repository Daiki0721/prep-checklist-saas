export interface AuthUser {
  id: number;
  username: string;
  email: string;
  first_name: string;
  last_name: string;
}

export interface GoogleLoginResponse {
  access: string;
  refresh: string;
  user: AuthUser;
}
