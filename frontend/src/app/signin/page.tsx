import type { Metadata } from "next";
import { Suspense } from "react";
import { SignInForm } from "./SignInForm";

export const metadata: Metadata = {
  title: "Sign in · SajhaNews",
};

export default function SignInPage() {
  return (
    <div className="mx-auto max-w-md space-y-6">
      <div className="space-y-2">
        <h1 className="font-serif text-3xl font-semibold">Sign in</h1>
        <p className="text-sm text-foreground/60">
          Reading is open to everyone. An account is needed for admin tools such as crawling and story
          corrections.
        </p>
      </div>
      <Suspense fallback={null}>
        <SignInForm />
      </Suspense>
    </div>
  );
}
