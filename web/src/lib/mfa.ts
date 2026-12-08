export type TotpMfaApi = {
  enroll(params: {
    factorType: "totp";
    friendlyName?: string;
    issuer?: string;
  }): Promise<{
    data: {
      id: string;
      totp: { qr_code: string; secret: string; uri: string };
    } | null;
    error: { message: string } | null;
  }>;
  challenge(params: { factorId: string }): Promise<{
    data: { id: string } | null;
    error: { message: string } | null;
  }>;
  verify(params: {
    factorId: string;
    challengeId: string;
    code: string;
  }): Promise<{ data: unknown; error: { message: string } | null }>;
  unenroll(params: { factorId: string }): Promise<{
    data: unknown;
    error: { message: string } | null;
  }>;
  listFactors(): Promise<{
    data: {
      totp: Array<{
        id: string;
        friendly_name?: string;
        status: string;
      }>;
    } | null;
    error: { message: string } | null;
  }>;
  getAuthenticatorAssuranceLevel(): Promise<{
    data: {
      currentLevel: "aal1" | "aal2" | null;
      nextLevel: "aal1" | "aal2" | null;
    } | null;
    error: { message: string } | null;
  }>;
};

export type TotpFactor = { id: string; friendlyName: string };
export type TotpEnrollment = TotpFactor & { qrImageUrl: string; secret: string };
export type LoginMfaChallenge = TotpFactor & { challengeId: string };

function fail(message: string): never {
  throw new Error(message);
}

export function needsMfaStep(
  currentLevel: "aal1" | "aal2" | null,
  nextLevel: "aal1" | "aal2" | null
): boolean {
  return currentLevel === "aal1" && nextLevel === "aal2";
}

export function totpQrImageUrl(qrCode: string): string {
  const raw = (qrCode ?? "").trim();
  if (!raw) return "";
  if (/^data:image\//i.test(raw) || /^https?:\/\//i.test(raw)) return raw;
  return `data:image/svg+xml;utf-8,${raw}`;
}

export async function enrollTotp(
  api: TotpMfaApi,
  friendlyName: string
): Promise<TotpEnrollment> {
  const name = (friendlyName ?? "").trim() || "Authenticator app";
  const { data, error } = await api.enroll({
    factorType: "totp",
    friendlyName: name,
  });
  if (error) fail(error.message || "Could not start enrollment. Try again.");
  if (!data?.id || !data?.totp?.secret)
    fail("The server did not return enrollment details. Try again.");
  return {
    id: data.id,
    friendlyName: name,
    qrImageUrl: totpQrImageUrl(data.totp.qr_code ?? ""),
    secret: data.totp.secret,
  };
}

export async function verifyTotpCode(
  api: TotpMfaApi,
  factorId: string,
  code: string
): Promise<void> {
  const clean = (code ?? "").trim();
  if (!/^\d{6}$/.test(clean))
    fail("Enter the 6-digit code from your authenticator app.");
  const { data: challenge, error: challengeError } = await api.challenge({
    factorId,
  });
  if (challengeError)
    fail(challengeError.message || "Could not start verification. Try again.");
  if (!challenge?.id) fail("The server did not return a challenge. Try again.");
  const { error } = await api.verify({
    factorId,
    challengeId: challenge.id,
    code: clean,
  });
  if (error) fail(error.message || "That code did not work. Try again.");
}

export async function unenrollTotp(
  api: TotpMfaApi,
  factorId: string
): Promise<void> {
  const { error } = await api.unenroll({ factorId });
  if (error) fail(error.message || "Could not remove the factor. Try again.");
}

function verifiedTotp(aal: {
  data: {
    totp: Array<{ id: string; friendly_name?: string; status: string }>;
  } | null;
}): TotpFactor[] {
  return (aal.data?.totp ?? [])
    .filter((f) => f?.status === "verified")
    .map((f, i) => ({
      id: f.id,
      friendlyName: (f.friendly_name ?? "").trim() || `Authenticator ${i + 1}`,
    }));
}

export async function listVerifiedTotp(
  api: TotpMfaApi
): Promise<TotpFactor[]> {
  const { data, error } = await api.listFactors();
  if (error) fail(error.message || "Could not load your factors. Try again.");
  return verifiedTotp({ data });
}

export async function startLoginMfaChallenge(
  api: TotpMfaApi
): Promise<LoginMfaChallenge | null> {
  const { data: aal, error: aalError } =
    await api.getAuthenticatorAssuranceLevel();
  if (aalError || !aal) return null;
  if (!needsMfaStep(aal.currentLevel, aal.nextLevel)) return null;
  const factors = await listVerifiedTotp(api);
  const factor = factors[0];
  if (!factor) return null;
  const { data: challenge, error: challengeError } = await api.challenge({
    factorId: factor.id,
  });
  if (challengeError || !challenge?.id) return null;
  return { ...factor, challengeId: challenge.id };
}

export async function confirmLoginMfaCode(
  api: TotpMfaApi,
  challenge: LoginMfaChallenge,
  code: string
): Promise<void> {
  const clean = (code ?? "").trim();
  if (!/^\d{6}$/.test(clean))
    fail("Enter the 6-digit code from your authenticator app.");
  const { error } = await api.verify({
    factorId: challenge.id,
    challengeId: challenge.challengeId,
    code: clean,
  });
  if (error) fail(error.message || "That code did not work. Try again.");
}
