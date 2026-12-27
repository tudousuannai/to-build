;;; T15: rebind a saved rectangular session without changing model-space entities.

(defun svt15:drawing ()
  (list (getvar "DWGPREFIX") (getvar "DWGNAME")))

(defun svt15:ready-p ()
  (and (= (getvar "DWGTITLED") 1) (= (getvar "TILEMODE") 1) (= (getvar "INSUNITS") 4)))

(defun svt15:open (/ state runner python drawing output)
  (cond
    ((not (svt15:ready-p)) (princ "\nOpen the saved millimetre drawing on the Model tab."))
    ((not (and (= (type *sv-python*) 'STR) (setq python (findfile *sv-python*))
               (= (type *sv-cad-root*) 'STR)
               (setq runner (findfile (svt11:path *sv-cad-root* "cad/resume_project.py")))
               (= (type *sv-job-root*) 'STR) (vl-file-directory-p *sv-job-root*)))
     (princ "\nConfigure the Survey Solver paths first."))
    ((not (setq state (getfiled "Open Survey Solver project snapshot" "" "json" 0))) nil)
    (t
     (setq drawing (svt15:drawing)
           output (vl-filename-mktemp "survey-resume-" *sv-job-root* ".txt"))
     (if (startapp python (strcat (svt11:quote-path runner) " " (svt11:quote-path state) " "
                                (svt11:quote-path (apply 'strcat drawing)) " "
                                (svt11:quote-path output)))
       (progn (setq svt15:pending (list drawing output))
              (princ "\nProject validation started. Run SVRESUME to restore the session."))
       (princ "\nCould not start the local snapshot validator."))))
  (princ))

(defun svt15:boundary (handles / data edges originals entity pieces valid handle)
  (setq valid (member (length handles) '(1 4)))
  (foreach handle handles
    (setq entity (handent handle)
          data (if entity (entget entity))
          pieces (if data (svt11:edges entity)))
    (if (and pieces (= (cdr (assoc 410 data)) "Model")
             (or (= (length handles) 1) (= (cdr (assoc 0 data)) "LINE")))
      (setq edges (append edges pieces) originals (cons data originals))
      (setq valid nil)))
  (if (and valid (setq pieces (svt11:rectangle edges)))
    (list pieces (reverse originals))))

(defun svt15:same-sketch (saved actual / same snapshot point)
  (setq same (= (length saved) (length actual)))
  (while (and same saved actual)
    (setq snapshot (car saved) point (car actual)
          same (and (equal (car snapshot) (car point))
                    (= (atof (cadr snapshot)) (atof (svt11:num (cadr point))))
                    (= (atof (caddr snapshot)) (atof (svt11:num (caddr point)))))
          saved (cdr saved) actual (cdr actual)))
  same)

(defun svt15:layout-entities (groups / path stream group handle entity data originals valid line)
  (setq valid (and svt12:installed groups (/= (getvar "LISPSYS") 0))
        path (vl-filename-mktemp "survey-check-" *sv-job-root* ".tsv"))
  (if (and valid (setq stream (open path "w" "utf8")))
    (progn
      (foreach group groups
        (setq handle (car group) entity (handent handle) data (if entity (entget entity)))
        (if (and data (equal (cdr (assoc 410 data)) "Model"))
          (progn
            (svt12:write-entity entity stream)
            (setq originals (cons data originals)))
          (setq valid nil)))
      (close stream)
      (setq stream (open path "r" "utf8"))
      (foreach group groups
        (foreach line (cdr group)
          (if (not (equal line (read-line stream))) (setq valid nil))))
      (if (read-line stream) (setq valid nil))
      (close stream)
      (vl-file-delete path)
      (if valid (reverse originals)))))

(defun svt15:bind (payload / inner outer refs originals layout)
  (setq layout (equal (car payload) "layout"))
  (if (and (= (length payload) 8)
           (if layout
             (and (setq originals (svt15:layout-entities (cadr payload)))
                  (setq refs (mapcar '(lambda (point)
                    (list (car point) (atof (cadr point)) (atof (caddr point)) 0.0)) (nth 2 payload))))
             (and
           (setq inner (svt15:boundary (car payload)))
           (setq outer (svt15:boundary (cadr payload)))
           (svt11:inside (car inner) (car outer))
           (setq refs (mapcar 'cons '("P1" "P2" "P3" "P4" "P5" "P6" "P7" "P8")
                              (append (car inner) (car outer))))
           (svt15:same-sketch (nth 2 payload) refs)
           (setq originals (append (cadr inner) (cadr outer))))))
    (progn
      (setq svt11:refs refs svt11:drawing (svt15:drawing)
            svt11:originals originals
            svt11:inner-count (if (not layout) (length (cadr inner)))
            svt11:measurements (nth 3 payload) svt13:history (nth 4 payload)
            svt15:config (nth 5 payload) svt15:confirmation (nth 6 payload)
            svt15:datum (if (not layout) (nth 7 payload))
            svt15:layout (if layout (nth 7 payload)) svt11:job nil)
      (redraw)
      (princ (strcat "\nRestored " (itoa (length svt11:measurements)) " saved measurements."))
      (if svt15:confirmation
        (princ "\nThe saved snapshot has a confirmed candidate. Use SVS for a new preview."))
      t)))

(defun svt15:resume (/ stream line payload result)
  (cond
    ((not (and svt15:pending (svt15:ready-p) (equal (car svt15:pending) (svt15:drawing))))
     (princ "\nRun SVOPEN in this drawing first."))
    ((not (setq stream (open (cadr svt15:pending) "r")))
     (princ "\nNo validated session yet. Check that the selected project matches the drawing."))
    (t
     (setq line (read-line stream))
     (close stream)
     (setq payload (if line (vl-catch-all-apply 'read (list line))))
     (if (and payload (not (vl-catch-all-error-p payload)))
       (setq result (vl-catch-all-apply 'svt15:bind (list payload))))
     (if (or (null result) (vl-catch-all-error-p result))
       (princ "\nSaved handles or rectangle geometry do not match. The session was kept."))
     (vl-file-delete (cadr svt15:pending))
     (setq svt15:pending nil)))
  (princ))

(defun svt15:install (/ names name conflicts)
  (if (not svt15:installed)
    (if (not svt13:installed)
      (princ "\nLoad the Survey Solver rectangle adapter and measurement editor first.")
      (progn
        (setq names '("SVOPEN" "SVRESUME"))
        (foreach name names
          (if (or (getcname (strcat "_" name)) (getcname name)
                  (car (atoms-family 1 (list (strcat "C:" name)))))
            (setq conflicts (cons name conflicts))))
        (if conflicts
          (progn (princ "\nSurvey Solver resume commands already in use: ") (prin1 conflicts))
          (progn
            (eval '(defun c:SVOPEN () (svt15:open)))
            (eval '(defun c:SVRESUME () (svt15:resume)))
            (setq svt15:installed t))))))
  (princ))

(svt15:install)
