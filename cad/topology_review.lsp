;;; Capture only selected model-space geometry for read-only topology review.

(defun svt12:join (fields / output field)
  (setq output (car fields))
  (foreach field (cdr fields) (setq output (strcat output (chr 9) field)))
  output)

(defun svt12:write-vertex (point bulge stream)
  (write-line (svt12:join (cons "VERTEX" (mapcar 'svt11:num (append point (list bulge))))) stream))

(defun svt12:entity-header (data kind closed stream)
  (write-line (svt12:join (list "ENTITY" (cdr (assoc 5 data)) kind
                                (cdr (assoc 8 data)) (if closed "1" "0"))) stream))

(defun svt12:lw-vertices (entity data stream / point bulge elevation item)
  (setq elevation (cond ((cdr (assoc 38 data))) (t 0.0)) bulge 0.0)
  (foreach item data
    (cond
      ((= (car item) 10)
       (if point (svt12:write-vertex point bulge stream))
       (setq point (trans (append (cdr item) (list elevation)) entity 0) bulge 0.0))
      ((= (car item) 42) (setq bulge (cdr item)))))
  (if point (svt12:write-vertex point bulge stream)))

(defun svt12:poly-vertices (entity data stream / elevation node row xy)
  (setq elevation (caddr (cdr (assoc 10 data))) node (entnext entity))
  (while (and node (setq row (entget node)) (= (cdr (assoc 0 row)) "VERTEX"))
    (setq xy (cdr (assoc 10 row)))
    (svt12:write-vertex (trans (list (car xy) (cadr xy) elevation) entity 0)
                       (cond ((cdr (assoc 42 row))) (t 0.0)) stream)
    (setq node (entnext node))))

(defun svt12:write-entity (entity stream / data kind flags)
  (setq data (entget entity) kind (cdr (assoc 0 data))
        flags (cond ((cdr (assoc 70 data))) (t 0)))
  (if (and (= kind "POLYLINE") (/= (logand flags 126) 0))
    (setq kind "UNSUPPORTED_POLYLINE"))
  (svt12:entity-header data kind (/= (logand flags 1) 0) stream)
  (cond
    ((= kind "LINE")
     (svt12:write-vertex (cdr (assoc 10 data)) 0.0 stream)
     (svt12:write-vertex (cdr (assoc 11 data)) 0.0 stream))
    ((= kind "LWPOLYLINE") (svt12:lw-vertices entity data stream))
    ((= kind "POLYLINE") (svt12:poly-vertices entity data stream))))

(defun svt12:capture (selection tolerance layer path / stream index)
  (if (setq stream (open path "w" "utf8"))
    (progn
      (write-line (svt12:join (list "OPTIONS" "mm" (svt11:num tolerance) layer)) stream)
      (setq index 0)
      (repeat (sslength selection)
        (svt12:write-entity (ssname selection index) stream)
        (setq index (1+ index)))
      (close stream)
      t)))

(defun svt12:start (/ selection layer tolerance python runner root job)
  (setq svt12:job nil
        python (if (= (type *sv-python*) 'STR) (findfile *sv-python*))
        runner (if (= (type *sv-cad-root*) 'STR)
                 (findfile (svt11:path *sv-cad-root* "cad/run_topology.py")))
        root (if (and (= (type *sv-job-root*) 'STR) (vl-file-directory-p *sv-job-root*))
               *sv-job-root*))
  (cond
    ((or (/= (getvar "TILEMODE") 1) (/= (getvar "INSUNITS") 4))
     (princ "\nTopology review requires model space with millimetre units."))
    ((not (and python runner root)) (princ "\nConfigure the Survey Solver paths first."))
    ((= (getvar "LISPSYS") 0) (princ "\nTopology capture requires AutoCAD Unicode AutoLISP."))
    (t
     (princ "\nSelect model-space sketch entities: ")
     (if (setq selection (ssget '((410 . "Model"))))
       (progn
         (setq layer (getstring t "\nDedicated opening layer <OPENINGS>: "))
         (if (= layer "") (setq layer "OPENINGS"))
         (initget 4)
         (setq tolerance (getreal "\nRepair suggestion tolerance in mm <0>: "))
         (if (not tolerance) (setq tolerance 0.0))
         (setq job (vl-filename-mktemp "survey-topology-" root ""))
         (if (and (vl-mkdir job)
                  (svt12:capture selection tolerance layer (svt11:path job "topology.tsv"))
                  (startapp python (strcat (svt11:quote-path runner) " " (svt11:quote-path job))))
           (progn (setq svt12:job job) (princ (strcat "\nTopology job started: " job)))
           (princ "\nUnable to submit the topology selection."))))))
  (princ))

(defun svt12:show (/ stream row)
  (cond
    ((not svt12:job) (princ "\nRun SVTOPO first."))
    ((not (setq stream (open (svt11:path svt12:job "topology-summary.tsv") "r")))
     (princ "\nTopology summary is not ready."))
    (t
     (setq row (svt11:split-tsv (read-line stream)))
     (close stream)
     (if (and (= (length row) 6) (= (car row) "REVIEW"))
       (princ (strcat "\nTopology candidates: " (nth 1 row) " segments, " (nth 2 row)
                      " boundaries, " (nth 3 row) " openings, " (nth 4 row) " suggestions, "
                      (nth 5 row) " diagnostics."))
       (princ "\nTopology capture was rejected or the summary is invalid."))
     (princ (strcat "\nReview report: " (svt11:path svt12:job "topology-response.json")))))
  (princ))

(if (not svt12:installed)
  (if (or (not svt11:installed) (getcname "SVTOPO") (getcname "SVTOPCHECK")
          (member "C:SVTOPO" (atoms-family 1)) (member "C:SVTOPCHECK" (atoms-family 1)))
    (princ "\nLoad the rectangle adapter first and check topology command names.")
    (progn
      (eval '(defun c:SVTOPO () (svt12:start)))
      (eval '(defun c:SVTOPCHECK () (svt12:show)))
      (setq svt12:installed t)
      (princ "\nTopology review commands: SVTOPO, SVTOPCHECK."))))
(princ)
