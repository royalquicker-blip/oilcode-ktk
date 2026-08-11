import Keycloak from "keycloak-js";

import { config } from "./config";

const LOCAL_TOKEN_KEY = "oilcode-token";

const keycloak =
  config.authMode === "keycloak"
    ? new Keycloak({
        url: config.keycloakUrl,
        realm: config.keycloakRealm,
        clientId: config.keycloakClientId,
      })
    : null;

let initialization: Promise<boolean> | null = null;

export function initAuth(): Promise<boolean> {
  if (!keycloak) {
    return Promise.resolve(Boolean(sessionStorage.getItem(LOCAL_TOKEN_KEY)));
  }
  initialization ??= keycloak.init({
    onLoad: "login-required",
    checkLoginIframe: false,
    pkceMethod: "S256",
  });
  return initialization;
}

export async function getAccessToken(): Promise<string> {
  if (!keycloak) return sessionStorage.getItem(LOCAL_TOKEN_KEY) ?? "";
  await keycloak.updateToken(30);
  return keycloak.token ?? "";
}

export function setLocalAccessToken(token: string): void {
  sessionStorage.setItem(LOCAL_TOKEN_KEY, token);
}

export async function logout(): Promise<void> {
  sessionStorage.removeItem(LOCAL_TOKEN_KEY);
  sessionStorage.removeItem("oilcode-workspace");
  if (keycloak) {
    await keycloak.logout({ redirectUri: window.location.origin });
  }
}

export const usesLocalAuth = config.authMode === "local";
