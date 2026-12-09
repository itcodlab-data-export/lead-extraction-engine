"use client";
import { createContext, useContext } from "react";
import type { Me } from "@/lib/api";

export const SessionContext = createContext<Me | null>(null);
export const useSession = () => useContext(SessionContext);
