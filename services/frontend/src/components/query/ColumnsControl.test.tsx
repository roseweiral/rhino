import { afterEach, describe, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import ColumnsControl from './ColumnsControl'
import { DEFAULT_VISIBLE_COLUMNS } from '../../lib/eventsQuery'

afterEach(cleanup)

describe('ColumnsControl', () => {
  it('checks default-visible columns and unchecks the rest', () => {
    render(<ColumnsControl visibleColumns={new Set(DEFAULT_VISIBLE_COLUMNS)} onToggle={vi.fn()} />)
    expect(screen.getByLabelText('Date/time')).toBeChecked()
    expect(screen.getByLabelText('Database user')).toBeChecked()
    expect(screen.getByLabelText('IP address')).not.toBeChecked()
    expect(screen.getByLabelText('Server type')).not.toBeChecked()
  })

  it('toggling a hidden column calls onToggle with its field name', () => {
    const onToggle = vi.fn()
    render(<ColumnsControl visibleColumns={new Set(DEFAULT_VISIBLE_COLUMNS)} onToggle={onToggle} />)
    fireEvent.click(screen.getByLabelText('IP address'))
    expect(onToggle).toHaveBeenCalledWith('ip_address')
  })

  it('toggling a visible default column also calls onToggle -- any column can be hidden', () => {
    const onToggle = vi.fn()
    render(<ColumnsControl visibleColumns={new Set(DEFAULT_VISIBLE_COLUMNS)} onToggle={onToggle} />)
    fireEvent.click(screen.getByLabelText('Date/time'))
    expect(onToggle).toHaveBeenCalledWith('date_time')
  })
})
