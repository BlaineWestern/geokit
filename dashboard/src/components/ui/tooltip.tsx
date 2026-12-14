"use client";
import * as React from "react";
import { Tooltip as P } from "radix-ui";
import { cn } from "@/lib/utils";

function Tip({ content, children }: { content: React.ReactNode; children: React.ReactNode }) {
  return (
    <P.Provider delayDuration={150}>
      <P.Root>
        <P.Trigger asChild>{children}</P.Trigger>
        <P.Portal><P.Content sideOffset={4} className={cn("bg-foreground text-background z-50 max-w-xs rounded-md px-2.5 py-1.5 text-xs")}>{content}</P.Content></P.Portal>
      </P.Root>
    </P.Provider>
  );
}
export { Tip };
