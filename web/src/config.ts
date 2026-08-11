type RuntimeConfig = {
  AUTH_MODE?: "local" | "keycloak";
  KEYCLOAK_URL?: string;
  KEYCLOAK_REALM?: string;
  KEYCLOAK_CLIENT_ID?: string;
};

declare global {
  interface Window {
    __OILCODE_CONFIG__?: RuntimeConfig;
  }
}

const runtime = window.__OILCODE_CONFIG__ ?? {};

export const config = {
  authMode: runtime.AUTH_MODE ?? "local",
  keycloakUrl: runtime.KEYCLOAK_URL ?? "https://keycloak.example.com",
  keycloakRealm: runtime.KEYCLOAK_REALM ?? "oilcode",
  keycloakClientId: runtime.KEYCLOAK_CLIENT_ID ?? "oilcode-web",
};
