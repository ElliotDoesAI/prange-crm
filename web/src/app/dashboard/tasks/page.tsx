import { redirect } from "next/navigation";
export default function Tasks() {
  redirect("/dashboard/contacts?tab=tasks");
}
