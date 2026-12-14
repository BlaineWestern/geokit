"use client";
import * as React from "react";
import { ToggleGroup as P } from "radix-ui";
import { cn } from "@/lib/utils";

function ToggleGroup({ className, ...props }: React.ComponentProps<typeof P.Root>) {
  return <P.Root className={cn("inline-flex w-fit items-center rounded-md border p-0.5", className)} {...props} />;
}
function ToggleGroupItem({ className, ...props }: React.ComponentProps<typeof P.Item>) {
  return <P.Item className={cn("text-muted-foreground hover:text-foreground data-[state=on]:bg-muted data-[state=on]:text-foreground inline-flex h-7 items-center gap-1.5 rounded-sm px-2.5 text-sm font-medium whitespace-nowrap transition-colors", className)} {...props} />;
}
export { ToggleGroup, ToggleGroupItem };
