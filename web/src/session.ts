import { createContext, useContext } from "react";
import type { User } from "./api";

export const SessionContext = createContext<User | null>(null);

export function useSession(): User {
  const user = useContext(SessionContext);
  if (!user) throw new Error("useSession needs a signed-in user");
  return user;
}

export const canDecide = (user: User) => user.role !== "viewer";
