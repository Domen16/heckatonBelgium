import { redirect } from "next/navigation";

export default function Home() {
  redirect("/workspace"); // the personalised homepage; it sends new users to onboarding first
}
