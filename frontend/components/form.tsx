"use client";

import { forwardRef, useEffect, useImperativeHandle, useRef, useState, type ComponentPropsWithoutRef, type InputHTMLAttributes, type RefObject, type TextareaHTMLAttributes } from "react";
import { Form as AntForm, Input as AntInput, type InputRef } from "antd";
import type { TextAreaRef } from "antd/es/input/TextArea";

// 保留原生表单事件和 FormData，组件替换不改变现有业务提交逻辑。
export const Form = forwardRef<HTMLFormElement, ComponentPropsWithoutRef<"form"> & { disabled?: boolean }>(function Form({ children, className = "", disabled, ...props }, ref) {
  return <AntForm component={false} layout="vertical" disabled={disabled}>
    <form {...props} ref={ref} className={`app-form ${className}`}>{children}</form>
  </AntForm>;
});

export const FormItem = AntForm.Item;

type FieldValue = InputHTMLAttributes<HTMLInputElement>["value"];

function useNativeValue(elementRef: RefObject<HTMLInputElement | HTMLTextAreaElement | null>, value: FieldValue, defaultValue: FieldValue) {
  const [internalValue, setInternalValue] = useState(defaultValue ?? "");
  const controlled = value !== undefined;
  useEffect(() => {
    const element = elementRef.current;
    if (!element || element.type === "file" || controlled) return;
    // 后台通过原生事件恢复草稿，重置则回到首次显示的默认值。
    const restore = () => setInternalValue(element.value);
    const reset = (event: Event) => queueMicrotask(() => {
      if (!event.defaultPrevented) setInternalValue(defaultValue ?? "");
    });
    const form = element.form;
    element.addEventListener("change", restore);
    form?.addEventListener("reset", reset);
    return () => { element.removeEventListener("change", restore); form?.removeEventListener("reset", reset); };
  }, [elementRef, controlled, defaultValue]);
  return [controlled ? value : internalValue, (next: string) => { if (!controlled) setInternalValue(next); }] as const;
}

export const Input = forwardRef<HTMLInputElement, Omit<InputHTMLAttributes<HTMLInputElement>, "size" | "prefix">>(function Input({ type, value, defaultValue, onChange, ...props }, ref) {
  const elementRef = useRef<HTMLInputElement>(null);
  const [fieldValue, setFieldValue] = useNativeValue(elementRef, value, defaultValue);
  useImperativeHandle(ref, () => elementRef.current!);
  // 文件字段保留原生 Files 和重置行为，不改变现有上传协议。
  if (type === "file") return <input {...props} type="file" onChange={onChange} ref={elementRef} />;
  const inputProps = { ...props, value: fieldValue, onChange: (event: React.ChangeEvent<HTMLInputElement>) => { setFieldValue(event.currentTarget.value); onChange?.(event); }, ref: (input: InputRef | null) => { elementRef.current = input?.input ?? null; } };
  return type === "password" ? <AntInput.Password {...inputProps} /> : <AntInput {...inputProps} type={type} />;
});

export const TextArea = forwardRef<HTMLTextAreaElement, Omit<TextareaHTMLAttributes<HTMLTextAreaElement>, "onResize">>(function TextArea({ value, defaultValue, onChange, ...props }, ref) {
  const elementRef = useRef<HTMLTextAreaElement>(null);
  const [fieldValue, setFieldValue] = useNativeValue(elementRef, value, defaultValue);
  useImperativeHandle(ref, () => elementRef.current!);
  return <AntInput.TextArea {...props} value={fieldValue} onChange={event => { setFieldValue(event.currentTarget.value); onChange?.(event); }}
    ref={(input: TextAreaRef | null) => { elementRef.current = input?.resizableTextArea?.textArea ?? null; }} />;
});
