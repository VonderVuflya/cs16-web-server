import type { ComponentProps } from "react"
import * as CheckboxPrimitive from "@radix-ui/react-checkbox"
import * as SliderPrimitive from "@radix-ui/react-slider"
import { Slot } from "@radix-ui/react-slot"
import { cva, type VariantProps } from "class-variance-authority"
import { Check, ChevronDown } from "lucide-react"

const buttonVariants = cva("button", {
  variants: {
    variant: { default: "primary", outline: "outline", danger: "danger" },
    size: { default: "", small: "small" },
  },
  defaultVariants: { variant: "default", size: "default" },
})

export function Button({
  asChild, variant, size, className, ...props
}: ComponentProps<"button"> & VariantProps<typeof buttonVariants> & { asChild?: boolean }) {
  const Component = asChild ? Slot : "button"
  return <Component data-slot="button" className={buttonVariants({ variant, size, className })} {...props} />
}

export function Card({ className = "", ...props }: ComponentProps<"section">) {
  return <section data-slot="card" className={`card ${className}`} {...props} />
}

export function Input(props: ComponentProps<"input">) {
  return <input data-slot="input" {...props} />
}

export function NativeSelect(props: ComponentProps<"select">) {
  return (
    <span className="select">
      <select data-slot="native-select" {...props} />
      <ChevronDown size={16} aria-hidden="true" />
    </span>
  )
}

export function Checkbox(props: ComponentProps<typeof CheckboxPrimitive.Root>) {
  return (
    <CheckboxPrimitive.Root data-slot="checkbox" className="checkbox" {...props}>
      <CheckboxPrimitive.Indicator><Check size={14} /></CheckboxPrimitive.Indicator>
    </CheckboxPrimitive.Root>
  )
}

export function Slider(props: ComponentProps<typeof SliderPrimitive.Root>) {
  return (
    <SliderPrimitive.Root data-slot="slider" className="slider" {...props}>
      <SliderPrimitive.Track className="slider-track"><SliderPrimitive.Range /></SliderPrimitive.Track>
      <SliderPrimitive.Thumb className="slider-thumb" aria-label="Гравитация" />
    </SliderPrimitive.Root>
  )
}
