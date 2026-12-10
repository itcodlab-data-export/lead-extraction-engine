import type { Metadata, Viewport } from "next";
import "./globals.css";
import { Toaster } from "@/components/ui/sonner";

export const metadata: Metadata = { title: "The Signal — by IT Cod Lab", description: "Intent signals, CRM and outreach workspace" };
export const viewport: Viewport = { width: "device-width", initialScale: 1, themeColor: "#F5F5F7" };

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en">
      <body className="min-h-screen overflow-x-hidden bg-canvas text-ink antialiased">
        {children}
        <Toaster />
      </body>
    </html>
  );
}
