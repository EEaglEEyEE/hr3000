import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { apiClient, unwrap } from '../client'
import type { components } from '../schema'

export type FaceStatus = components['schemas']['FaceStatusResponse']

/** Gesichtsprüfung am Tablet (freiwillig, biometrisch): nur der Stand – der Merkmalswert verlässt den Server nie. */
export function useEmployeeFaceQuery(employeeId: number, enabled = true) {
  return useQuery({
    queryKey: ['face', employeeId],
    enabled,
    queryFn: async () => unwrap(await apiClient.GET('/employees/{employee_id}/face', { params: { path: { employee_id: employeeId } } })),
  })
}

export function useDeleteEmployeeFaceMutation(employeeId: number) {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: async () => {
      const result = await apiClient.DELETE('/employees/{employee_id}/face', { params: { path: { employee_id: employeeId } } })
      if (result.error !== undefined) throw new Error('Löschen fehlgeschlagen.')
    },
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ['face', employeeId] })
    },
  })
}

export function useOwnFaceQuery() {
  return useQuery({
    queryKey: ['face', 'me'],
    queryFn: async () => unwrap(await apiClient.GET('/me/face')),
  })
}

export function useDeleteOwnFaceMutation() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: async () => {
      const result = await apiClient.DELETE('/me/face')
      if (result.error !== undefined) throw new Error('Widerruf fehlgeschlagen.')
    },
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ['face', 'me'] })
    },
  })
}
