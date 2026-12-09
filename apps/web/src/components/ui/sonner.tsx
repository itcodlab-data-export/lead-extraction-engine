"use client";
import { Toaster as Sonner, toast } from "sonner";

export function Toaster() {
  return <Sonner position="top-center" toastOptions={{ style: { borderRadius: 12, border: "1px solid #E5E5EA", background: "#FFFFFF", color: "#1D1D1F", fontSize: 14 } }} />;
}
export { toast };
