import { afterEach, describe, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import PaginationControls from './PaginationControls'

afterEach(cleanup)

describe('PaginationControls', () => {
  it('shows the current page and total pages', () => {
    render(
      <PaginationControls
        page={2}
        pageSize={100}
        totalPages={5}
        disabled={false}
        onGoToPage={vi.fn()}
        onChangePageSize={vi.fn()}
      />,
    )
    expect(screen.getByText('Page 2 of 5')).toBeInTheDocument()
  })

  it('disables Previous/First on the first page and Next/Last on the last page', () => {
    const { rerender } = render(
      <PaginationControls
        page={1}
        pageSize={100}
        totalPages={5}
        disabled={false}
        onGoToPage={vi.fn()}
        onChangePageSize={vi.fn()}
      />,
    )
    expect(screen.getByRole('button', { name: 'Previous' })).toBeDisabled()
    expect(screen.getByRole('button', { name: 'First' })).toBeDisabled()
    expect(screen.getByRole('button', { name: 'Next' })).not.toBeDisabled()

    rerender(
      <PaginationControls
        page={5}
        pageSize={100}
        totalPages={5}
        disabled={false}
        onGoToPage={vi.fn()}
        onChangePageSize={vi.fn()}
      />,
    )
    expect(screen.getByRole('button', { name: 'Next' })).toBeDisabled()
    expect(screen.getByRole('button', { name: 'Last' })).toBeDisabled()
  })

  it('clicking Next calls onGoToPage with page + 1', () => {
    const onGoToPage = vi.fn()
    render(
      <PaginationControls
        page={2}
        pageSize={100}
        totalPages={5}
        disabled={false}
        onGoToPage={onGoToPage}
        onChangePageSize={vi.fn()}
      />,
    )
    fireEvent.click(screen.getByRole('button', { name: 'Next' }))
    expect(onGoToPage).toHaveBeenCalledWith(3)
  })

  it('clicking First/Last jumps to page 1 / totalPages', () => {
    const onGoToPage = vi.fn()
    render(
      <PaginationControls
        page={3}
        pageSize={100}
        totalPages={5}
        disabled={false}
        onGoToPage={onGoToPage}
        onChangePageSize={vi.fn()}
      />,
    )
    fireEvent.click(screen.getByRole('button', { name: 'First' }))
    expect(onGoToPage).toHaveBeenCalledWith(1)
    fireEvent.click(screen.getByRole('button', { name: 'Last' }))
    expect(onGoToPage).toHaveBeenCalledWith(5)
  })

  it('changing the page-size select calls onChangePageSize with the numeric value', () => {
    const onChangePageSize = vi.fn()
    render(
      <PaginationControls
        page={1}
        pageSize={100}
        totalPages={5}
        disabled={false}
        onGoToPage={vi.fn()}
        onChangePageSize={onChangePageSize}
      />,
    )
    fireEvent.change(screen.getByLabelText('Page size'), { target: { value: '250' } })
    expect(onChangePageSize).toHaveBeenCalledWith(250)
  })

  it('offers exactly the allowed page sizes', () => {
    render(
      <PaginationControls
        page={1}
        pageSize={100}
        totalPages={5}
        disabled={false}
        onGoToPage={vi.fn()}
        onChangePageSize={vi.fn()}
      />,
    )
    const options = screen.getAllByRole('option').map((option) => option.textContent)
    expect(options).toEqual(['50', '100', '250', '500'])
  })

  it('disables all navigation while a request is in flight', () => {
    render(
      <PaginationControls
        page={2}
        pageSize={100}
        totalPages={5}
        disabled={true}
        onGoToPage={vi.fn()}
        onChangePageSize={vi.fn()}
      />,
    )
    expect(screen.getByRole('button', { name: 'Next' })).toBeDisabled()
    expect(screen.getByRole('button', { name: 'Previous' })).toBeDisabled()
  })
})
