import type { Metadata } from "next";
import { Source_Sans_3, Source_Serif_4 } from "next/font/google";
import Link from "next/link";
import { AuthStatus } from "@/components/AuthStatus";
import { MobileBottomNav } from "@/components/MobileBottomNav";
import { SiteNav } from "@/components/SiteNav";
import { AuthProvider } from "@/lib/auth";
import "./globals.css";

const sourceSans = Source_Sans_3({
  variable: "--font-source-sans",
  subsets: ["latin"],
  weight: ["400", "500", "600", "700"],
});

const sourceSerif = Source_Serif_4({
  variable: "--font-source-serif",
  subsets: ["latin"],
  weight: ["600", "700"],
});

export const metadata: Metadata = {
  title: {
    default: "SajhaNews — The news, seen together",
    template: "%s | SajhaNews",
  },
  description: "Compare how independent Nepali and international outlets cover the same stories.",
  icons: { icon: "/logo.svg", shortcut: "/logo.svg", apple: "/logo.svg" },
};

export default function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  return (
    <html lang="en" className={`${sourceSans.variable} ${sourceSerif.variable} h-full antialiased`}>
      <body className="flex min-h-full flex-col bg-background text-foreground">
        <AuthProvider>
        <header className="border-b-2 border-foreground bg-background">
          <div className="mx-auto max-w-6xl px-4 sm:px-6">
            <div className="flex flex-wrap items-end justify-between gap-x-8 gap-y-3 pt-5 sm:pt-7">
              <Link
                href="/"
                className="group flex items-end gap-3 font-serif text-[2.05rem] font-semibold leading-none tracking-tight whitespace-nowrap"
              >
                <span className="relative"><span className="text-accent">S</span>ajhaNews<span className="absolute -bottom-2 left-0 h-0.5 w-8 bg-accent transition-[width] group-hover:w-full" /></span>
              </Link>
              <div className="flex items-center gap-5">
                <p className="hidden items-center gap-2 text-xs uppercase tracking-[0.12em] text-foreground/50 sm:flex">
                  <span className="h-1.5 w-1.5 rounded-full bg-accent" aria-hidden="true" />
                  Nepal coverage, compared
                </p>
                <AuthStatus />
              </div>
            </div>
            <div className="hidden sm:block">
              <SiteNav />
            </div>
          </div>
        </header>

        <main className="mx-auto w-full max-w-6xl flex-1 px-4 pt-8 pb-24 sm:px-6 sm:py-8">{children}</main>

        <MobileBottomNav />

        <footer className="border-t border-foreground/20 py-6 text-center text-xs text-foreground/55">
          <p>
            © {new Date().getFullYear()} SajhaNews
            {" · "}
            <Link
              href="/sources"
              className="underline decoration-foreground/30 underline-offset-2 hover:text-foreground"
            >
              Sources
            </Link>
            {" · "}
            <Link
              href="/admin"
              className="underline decoration-foreground/30 underline-offset-2 hover:text-foreground"
            >
              Admin
            </Link>
          </p>
        </footer>
        </AuthProvider>
      </body>
    </html>
  );
}
