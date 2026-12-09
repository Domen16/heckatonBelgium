import type { Metadata } from "next";
import { BackLink } from "@/components/back-link";
import { PageHeader } from "@/components/page-header";
import { NewsletterForm } from "../newsletter-form";

export const metadata: Metadata = { title: "New newsletter" };

export default function NewNewsletterPage() {
  return (
    <>
      <BackLink href="/newsletters">Newsletters</BackLink>
      <PageHeader
        title="New newsletter"
        description="Name it, write one prompt per section, and choose when it is sent. You can preview an issue before anything is emailed."
      />
      <NewsletterForm />
    </>
  );
}
