import { useEffect, useRef } from 'react'
import type { ComponentPropsWithoutRef, ReactNode } from 'react'
import type { FormProblem } from './experimentForm'

interface FieldLabel {
  name: string
  label: string
  error?: string
  hint?: string
}

function Field({ name, label, hint, error, children }: FieldLabel & { children: ReactNode }) {
  return (
    <div className="field">
      <label htmlFor={name}>{label}</label>
      {children}
      {hint && <small id={`${name}-hint`}>{hint}</small>}
      {error && <small className="field-error" id={`${name}-error`}>{error}</small>}
    </div>
  )
}

function attributes({ name, hint, error }: FieldLabel) {
  const describedBy = [hint && `${name}-hint`, error && `${name}-error`].filter(Boolean).join(' ')
  return { name, id: name, 'aria-invalid': Boolean(error), 'aria-describedby': describedBy || undefined }
}

export function InputField({ name, label, hint, error, ...input }: FieldLabel & ComponentPropsWithoutRef<'input'>) {
  const field = { name, label, hint, error }
  return <Field {...field}><input {...input} {...attributes(field)} /></Field>
}

export function SelectField({ name, label, hint, error, children, ...select }: FieldLabel & ComponentPropsWithoutRef<'select'>) {
  const field = { name, label, hint, error }
  return <Field {...field}><select {...select} {...attributes(field)}>{children}</select></Field>
}

export function ProblemNotice({ problem }: { problem: FormProblem | null }) {
  const alert = useRef<HTMLDivElement>(null)
  useEffect(() => {
    if (!problem) return
    const form = alert.current?.closest('form')
    const target = Object.keys(problem.fields)
      .map((name) => form?.elements.namedItem(name))
      .find((element): element is HTMLElement => element instanceof HTMLElement && !element.matches(':disabled'))
    const focus = target ?? alert.current
    focus?.focus()
  }, [problem])

  if (!problem) return null
  return <div className="notice error" role="alert" tabIndex={-1} ref={alert}>{problem.message}</div>
}
