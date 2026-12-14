"use client";
import { useEffect } from "react";
import { useRouter } from "next/navigation";

// Old page, kept so bookmarks still work.
export default function Moved() {
  const router = useRouter();
  useEffect(() => { router.replace("/brands"); }, [router]);
  return null;
}
