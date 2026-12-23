import { renderToStaticMarkup } from 'react-dom/server'
import { expect, test } from 'vitest'
import { App } from './App'

test('the application renders its main landmark and heading', () => {
  const markup = renderToStaticMarkup(<App />)

  expect(markup).toContain('<main>')
  expect(markup).toContain('<h1>SwarmLab</h1>')
})
