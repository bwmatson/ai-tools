/**
 * Setup's controls: operator screens, normal size (the guest screens scale
 * with useKiosk instead). Dark, so they read on the mirror too.
 */
import { useState, type ReactNode } from 'react'
import { Pressable, Text, TextInput, View, type TextInputProps } from 'react-native'
import { useEnsureVisible } from './keyboardScroll.tsx'

export function Section({ title, right, children }: { title: string; right?: ReactNode; children: ReactNode }) {
  return (
    <View className="mb-7">
      <View className="flex-row items-center justify-between mb-2">
        <Text className="text-muted text-xs font-semibold tracking-widest">{title}</Text>
        {right}
      </View>
      {children}
    </View>
  )
}

type Variant = 'primary' | 'secondary' | 'danger' | 'quiet'

const variants: Record<Variant, { box: string; text: string }> = {
  primary: { box: 'bg-accent', text: 'text-white font-semibold' },
  secondary: { box: 'bg-panel border border-line', text: 'text-ink' },
  danger: { box: 'bg-panel border border-red-900', text: 'text-red-400' },
  quiet: { box: '', text: 'text-accent' },
}

export function Button({
  label,
  onPress,
  variant = 'secondary',
  disabled = false,
  className = '',
}: {
  label: string
  onPress: () => void
  variant?: Variant
  disabled?: boolean
  className?: string
}) {
  const v = variants[variant]
  return (
    <Pressable
      accessibilityRole="button"
      accessibilityState={{ disabled }}
      disabled={disabled}
      onPress={onPress}
      className={`min-h-12 px-4 rounded-xl items-center justify-center active:opacity-70 ${v.box} ${disabled ? 'opacity-40' : ''} ${className}`}
    >
      <Text className={`text-base ${v.text}`}>{label}</Text>
    </Pressable>
  )
}

export function Segmented<T extends string>({
  options,
  value,
  onChange,
}: {
  options: { value: T; label: string }[]
  value: T
  onChange: (v: T) => void
}) {
  return (
    <View className="flex-row rounded-xl bg-panel border border-line p-1">
      {options.map((o) => {
        const on = o.value === value
        return (
          <Pressable
            key={o.value}
            accessibilityRole="radio"
            accessibilityState={{ selected: on }}
            onPress={() => onChange(o.value)}
            className={`flex-1 min-h-11 rounded-lg items-center justify-center ${on ? 'bg-accent' : ''}`}
          >
            <Text className={on ? 'text-white font-semibold' : 'text-muted'}>{o.label}</Text>
          </Pressable>
        )
      })}
    </View>
  )
}

export function Stepper({
  label,
  value,
  min,
  max,
  suffix,
  onChange,
}: {
  label: string
  value: number
  min: number
  max: number
  suffix: string
  onChange: (n: number) => void
}) {
  const step = (d: number) => onChange(Math.min(max, Math.max(min, value + d)))
  return (
    <View className="flex-row items-center justify-between py-2">
      <Text className="text-ink text-base flex-1">{label}</Text>
      <View className="flex-row items-center">
        <Pressable
          accessibilityLabel={`Less ${label}`}
          disabled={value <= min}
          onPress={() => step(-1)}
          className={`w-12 h-12 rounded-xl bg-panel border border-line items-center justify-center ${value <= min ? 'opacity-40' : ''}`}
        >
          <Text className="text-ink text-xl">−</Text>
        </Pressable>
        <Text className="text-ink text-lg w-16 text-center">
          {value} {suffix}
        </Text>
        <Pressable
          accessibilityLabel={`More ${label}`}
          disabled={value >= max}
          onPress={() => step(1)}
          className={`w-12 h-12 rounded-xl bg-panel border border-line items-center justify-center ${value >= max ? 'opacity-40' : ''}`}
        >
          <Text className="text-ink text-xl">+</Text>
        </Pressable>
      </View>
    </View>
  )
}

export function Field({ label, secret, ...input }: { label?: string; /** A password: dots by default, with an eye to show it as typed. */ secret?: boolean } & TextInputProps) {
  const [revealed, setRevealed] = useState(false)
  const ensureVisible = useEnsureVisible()
  return (
    <View className="mb-3">
      {label ? <Text className="text-muted text-sm mb-1">{label}</Text> : null}
      <View className="justify-center">
        <TextInput
          placeholderTextColor="#5b6374"
          className="min-h-12 rounded-xl bg-panel border border-line px-3 py-2 text-ink text-base"
          style={secret ? { paddingRight: 56 } : undefined}
          secureTextEntry={secret && !revealed}
          {...input}
          onFocus={(e) => {
            input.onFocus?.(e)
            ensureVisible?.()
          }}
        />
        {secret ? (
          <Pressable
            accessibilityRole="button"
            accessibilityLabel={revealed ? 'Hide password' : 'Show password'}
            onPress={() => setRevealed((r) => !r)}
            hitSlop={8}
            className="absolute right-0 w-12 h-12 items-center justify-center"
          >
            <Text className="text-xl" style={{ opacity: revealed ? 1 : 0.6 }}>{revealed ? '🙈' : '👁'}</Text>
          </Pressable>
        ) : null}
      </View>
    </View>
  )
}
