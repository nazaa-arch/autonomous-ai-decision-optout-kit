import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "Autonomous AI Decision-Log & UU PDP Opt-Out Kit",
  description:
    "Tamper-evident autonomous AI decision ledger and automated UU PDP (Pasal 8/9/10/11) objection & human-review console.",
};

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html lang="id">
      <body>{children}</body>
    </html>
  );
}
