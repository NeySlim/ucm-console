import { Route, Routes, useParams } from 'react-router'
import NotFound from '../../components/NotFound.jsx'
import Detail from './Detail.jsx'
import List from './List.jsx'

function DetailRoute() {
  const { id } = useParams()
  // a new instance is a new page: nothing of the previous one is kept
  return <Detail key={id} id={id} />
}

/** The instances zone: the list at /instances, one instance at /instances/:id. */
export default function Instances() {
  return (
    <Routes>
      <Route index element={<List />} />
      <Route path=":id" element={<DetailRoute />} />
      <Route path="*" element={<NotFound />} />
    </Routes>
  )
}
