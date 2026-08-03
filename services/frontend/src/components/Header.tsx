import RhinoGraphic from './RhinoGraphic'

interface HeaderProps {
  appName: string
}

export default function Header({ appName }: HeaderProps) {
  return (
    <header className="app-header">
      <RhinoGraphic />
      <div className="app-header__text">
        <h1>{appName}</h1>
        <p className="app-header__tagline">Event collection and audit processing</p>
      </div>
    </header>
  )
}
