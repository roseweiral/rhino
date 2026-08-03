import rhinoImage from '../assets/rhino.jpg'

const MASCOT_DESCRIPTION =
  'Rhino Logging mascot: a friendly cartoon rhino representing the Rhino Logging platform'

export default function RhinoGraphic() {
  return <img className="rhino-graphic" src={rhinoImage} alt={MASCOT_DESCRIPTION} width={160} height={160} />
}
