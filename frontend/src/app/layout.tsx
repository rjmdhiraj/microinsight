import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "MicroInsight | Observability & Explainable RCA",
  description: "Understand what's breaking. Discover why. Fix it faster.",
};

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html lang="en">
      <body>{children}</body>
    </html>
  );
}
