export function openPhone(target: {
  phone: string;
  contactId?: string | null;
  name?: string | null;
}) {
  if (/^\+?[0-9 ()-]+$/.test(target.phone))
    window.location.href = "tel:" + target.phone.replace(/[ ()-]/g, "");
}
