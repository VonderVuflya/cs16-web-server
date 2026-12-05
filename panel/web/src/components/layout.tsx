import type { ReactNode } from "react"
import { Gamepad2 } from "lucide-react"

export function Field({ label, children }: { label: string; children: ReactNode }) {
  return <label className="field">{label}{children}</label>
}

export function Header({ subtitle, children }: { subtitle: string; children?: ReactNode }) {
  return (
    <header className="header">
      <Gamepad2 className="gamepad" aria-hidden="true" />
      <div><h1>CS16 Control Panel</h1><p>{subtitle}</p></div>
      {children}
    </header>
  )
}
