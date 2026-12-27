;;; T14 read-only review prototype. Load after the T11 rectangle adapter.

(defun svt14:table (/ path stream line records)
  (if (and (svt11:current-p) svt11:job
           (setq path (findfile (svt11:path svt11:job "review.tsv")))
           (setq stream (open path "r")))
    (progn
      (while (setq line (read-line stream))
        (setq records (cons (svt11:split-tsv line) records)))
      (close stream)
      (reverse records))))

(defun svt14:report (/ records row tag)
  (if (setq records (svt14:table))
    (progn
      (foreach row records
        (setq tag (car row))
        (cond
          ((and (= tag "STATUS") (= (length row) 2))
           (princ (strcat "\nReview status " (cadr row) " (unconfirmed).")))
          ((and (= tag "READING") (= (length row) 10))
           (princ (strcat "\n" (cadr row) " " (caddr row) " " (nth 3 row) " > " (nth 4 row)
                          " measured " (nth 5 row) " mm, candidate " (nth 6 row)
                          ", residual " (nth 7 row) ", " (nth 8 row) " " (nth 9 row))))
          ((and (= tag "ISSUE") (= (length row) 4))
           (princ (strcat "\n" (cadr row) " " (caddr row) " " (nth 3 row))))))
      (princ (strcat "\nFull response: " svt11:job "/response.json")))
    (princ "\nNo current review summary. Run SVS and wait for the local process to finish."))
  (princ))

(defun svt14:view (/ mode records row color first second)
  (if (not (svt11:current-p))
    (princ "\nRun SVNEW on an unchanged millimetre source rectangle first.")
    (progn
      (initget "Source Overlay")
      (setq mode (getkword "\nDisplay [Source/Overlay] <Overlay>: "))
      (if (equal mode "Source")
        (progn (redraw) (princ "\nSource drawing view."))
        (progn
          (svt11:preview)
          (if (setq records (svt14:table))
            (foreach row records
              (if (and (= (length row) 10) (= (car row) "READING")
                       (setq color (cdr (assoc (cadr row)
                              '(("GREEN" . 3) ("YELLOW" . 2) ("RED" . 1) ("GRAY" . 8)))))
                       (setq first (cdr (assoc (nth 3 row) svt11:refs)))
                       (setq second (cdr (assoc (nth 4 row) svt11:refs))))
                (grdraw (trans first 0 1) (trans second 0 1) color 1))))
          (princ "\nDotted marks locate original measurement references. Use SVR for their meanings.")))))
  (princ))

(defun svt14:approve (/ root interpreter runner choice)
  (setq root (if (= (type *sv-cad-root*) 'STR) *sv-cad-root*)
        interpreter (if (= (type *sv-python*) 'STR) (findfile *sv-python*))
        runner (if root (findfile (svt11:path root "cad/confirm_review.py"))))
  (cond
    ((not (svt14:table)) (princ "\nRun SVS and inspect the current report first."))
    ((not (and interpreter runner)) (princ "\nConfigure the Survey Solver paths first."))
    (t
     (initget "Confirm Cancel")
     (setq choice (getkword "\nConfirm the current reviewed candidate [Confirm/Cancel] <Cancel>: "))
     (if (equal choice "Confirm")
       (if (startapp interpreter (strcat (svt11:quote-path runner) " " (svt11:quote-path svt11:job)
                                        (svt11:source-option)))
         (princ (strcat "\nConfirmation requested. Check for confirmed-state.json in " svt11:job))
         (princ "\nCould not start the local confirmation process.")))))
  (princ))

(defun svt14:install (/ name conflicts)
  (cond
    ((not svt11:installed) (princ "\nLoad the T11 rectangle adapter before the T14 review prototype."))
    ((not svt14:installed)
     (foreach name '("SVR" "SVVIEW" "SVA")
       (if (or (getcname (strcat "_" name)) (getcname name)
               (car (atoms-family 1 (list (strcat "C:" name)))))
         (setq conflicts (cons name conflicts))))
     (if conflicts
       (progn (princ "\nSurvey Solver review commands already in use: ") (prin1 (reverse conflicts)))
       (progn
         (eval '(defun c:SVR () (svt14:report)))
         (eval '(defun c:SVVIEW () (svt14:view)))
         (eval '(defun c:SVA () (svt14:approve)))
         (setq svt14:installed t)
         (princ "\nSurvey Solver read-only review prototype loaded.")))))
  (princ))

(svt14:install)
