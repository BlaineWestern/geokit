import * as React from "react";
import { cn } from "@/lib/utils";

function Alert({ className, tone = "default", ...props }: React.ComponentProps<"div"> & { tone?: "default" | "warning" | "critical" }) {
  return <div role="alert" className={cn("relative grid grid-cols-[auto_1fr] gap-x-3 gap-y-0.5 rounded-lg border px-4 py-3 text-sm [&>svg]:mt-0.5 [&>svg]:size-4",
    tone === "warning" && "border-[#fbb315]/60 bg-[#fbb315]/10", tone === "critical" && "border-[#dc3c3d]/50 bg-[#dc3c3d]/5 [&>svg]:text-[#dc3c3d]", className)} {...props} />;
}
function AlertTitle({ className, ...props }: React.ComponentProps<"div">) { return <div className={cn("col-start-2 font-medium", className)} {...props} />; }
function AlertDescription({ className, ...props }: React.ComponentProps<"div">) { return <div className={cn("text-muted-foreground col-start-2 text-sm", className)} {...props} />; }
export { Alert, AlertTitle, AlertDescription };
