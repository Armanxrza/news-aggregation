"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { cn } from "@/lib/utils";

const links = [
  { href: "/", label: "Feed" },
  { href: "/saved", label: "Saved" },
  { href: "/search", label: "Search" },
  { href: "/sources", label: "Sources" },
  { href: "/bias", label: "Framing" },
  { href: "/analytics", label: "Data desk" },
  { href: "/admin", label: "Admin" },
];

export function SiteNav() {
  const pathname = usePathname();

  return (
    <nav className="mt-4 flex flex-wrap items-center gap-x-6 gap-y-1 border-t border-foreground/15 py-2.5" aria-label="Primary">
      {links.map(({ href, label }) => {
        const active =
          href === "/"
            ? pathname === "/"
            : pathname === href || pathname.startsWith(`${href}/`);
        return (
          <Link
            key={href}
            href={href}
            className={cn(
              "border-b-2 py-1 text-sm transition-colors",
              active
                ? "border-accent font-semibold text-foreground"
                : "border-transparent text-foreground/60 hover:border-foreground/35 hover:text-foreground",
            )}
            aria-current={active ? "page" : undefined}
          >
            {label}
          </Link>
        );
      })}
    </nav>
  );
}
